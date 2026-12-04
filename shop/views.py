from functools import wraps

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .cart import SESSION_KEY, cart_lines, quantities, total_for
from .forms import CheckoutForm, PaymentForm, QuantityForm, RegistrationForm
from .models import Order, Product, User
from .services import CheckoutRejected, create_order, pay_order, sign_quote


def buyer_required(view):
    @login_required
    @wraps(view)
    def guarded(request, *args, **kwargs):
        if request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return guarded


@require_safe
def catalog(request):
    return render(request, "shop/catalog.html", {"products": Product.objects.all()})


@require_safe
def product_detail(request, sku):
    product = get_object_or_404(Product, sku=sku)
    return render(request, "shop/product.html", {"product": product})


@require_safe
def cart(request):
    items = quantities(request)
    lines = cart_lines(items)
    return render(request, "shop/cart.html", {
        "lines": lines, "total": total_for(lines), "shortage": any(not line.available for line in lines),
    })


@require_POST
def change_cart(request, sku, action):
    product = get_object_or_404(Product, sku=sku)
    items = quantities(request).copy()
    destination = "cart"
    if action == "remove":
        items.pop(sku, None)
        messages.success(request, "Позиция удалена из корзины.")
    elif action in ("add", "update"):
        form = QuantityForm(request.POST)
        if action == "add" and request.POST.get("source") == "product":
            destination = "product"
        elif action == "add" and request.POST.get("source") == "catalog":
            destination = "catalog"
        if not form.is_valid():
            messages.error(request, "Количество должно быть положительным целым числом.")
        else:
            amount = form.cleaned_data["quantity"] + (items.get(sku, 0) if action == "add" else 0)
            if amount > product.stock:
                messages.error(request, f"«{product.name}»: недостаточно товара. Остаток: {product.stock} шт.")
            elif action == "update" and sku not in items:
                messages.error(request, "Этой позиции нет в корзине.")
            else:
                items[sku] = amount
                messages.success(request, "Товар добавлен в корзину." if action == "add" else "Количество обновлено.")
    else:
        raise PermissionDenied
    request.session[SESSION_KEY] = items
    return redirect(destination, sku=sku) if destination == "product" else redirect(destination)


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("catalog")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = User.objects.create_user(**form.cleaned_data)
        except IntegrityError:
            form.add_error("email", "Аккаунт с таким email уже существует.")
        else:
            login(request, user)
            messages.success(request, "Аккаунт создан. Вы вошли в магазин.")
            return redirect("cart" if quantities(request) else "catalog")
    return render(request, "shop/auth.html", {"form": form, "registration": True})


@buyer_required
@require_http_methods(["GET", "POST"])
def checkout(request):
    items = quantities(request)
    if not items:
        messages.error(request, "Добавьте товары в корзину перед оформлением.")
        return redirect("cart")

    form = CheckoutForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            order = create_order(request.user, items, form.cleaned_data, request.POST.get("quote", ""))
        except CheckoutRejected as error:
            form.add_error(None, str(error))
        else:
            request.session.pop(SESSION_KEY, None)
            messages.success(request, "Заказ создан. Теперь его можно оплатить.")
            return redirect("order", number=order.number)

    lines = cart_lines(items)
    return render(request, "shop/checkout.html", {
        "form": form, "lines": lines, "total": total_for(lines), "quote": sign_quote(request.user, lines),
        "shortage": len(lines) != len(items) or any(not line.available for line in lines),
    })


@buyer_required
@require_safe
def history(request):
    return render(request, "shop/history.html", {"orders": Order.objects.filter(buyer=request.user)})


@login_required
@require_safe
def order_detail(request, number):
    orders = Order.objects.prefetch_related("lines")
    if not request.user.is_staff:
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    return render(request, "shop/order.html", {"order": order, "payment_form": PaymentForm()})


@buyer_required
@require_POST
def payment(request, number):
    get_object_or_404(Order, number=number, buyer=request.user)
    form = PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Выберите один из двух учебных исходов оплаты.")
    elif not pay_order(request.user, number, form.cleaned_data["outcome"]):
        messages.error(request, "Попытка оплаты этого заказа уже завершена.")
    return redirect("order", number=number)

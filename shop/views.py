from functools import wraps

from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_safe

from .cart import CART_KEY, can_fulfill, contents, read_lines, total_for
from .forms import CheckoutForm, EmailLoginForm, PaymentForm, QuantityForm, RegistrationForm
from .models import Order, Product, User
from .services import create_order, pay_order, sign_quote


def buyer_required(view):
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        if request.user.is_staff:
            raise PermissionDenied("Это действие доступно только покупателю.")
        return view(request, *args, **kwargs)
    return checked


class ShopLoginView(LoginView):
    template_name = "shop/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True


@never_cache
def register(request):
    if request.user.is_authenticated:
        return redirect("catalog")
    next_url = request.POST.get("next", "") if request.method == "POST" else request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = ""
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = User.objects.create_user(**form.cleaned_data)
        except IntegrityError:
            form.add_error("email", "Аккаунт с таким email уже есть.")
        else:
            auth_login(request, user)
            messages.success(request, "Аккаунт создан. Вы вошли в магазин.")
            return redirect(next_url or "catalog")
    return render(request, "shop/register.html", {"form": form, "next": next_url})


@require_POST
def logout(request):
    auth_logout(request)
    return redirect("catalog")


@require_safe
def catalog(request):
    return render(request, "shop/catalog.html", {"products": Product.objects.all()})


@require_safe
def product_detail(request, sku):
    return render(request, "shop/product.html", {"product": get_object_or_404(Product, sku=sku)})


def cart_context(request):
    cart = contents(request)
    lines = read_lines(cart)
    return {"lines": lines, "total": total_for(lines), "can_checkout": can_fulfill(cart, lines)}


@never_cache
@require_safe
def cart_detail(request):
    return render(request, "shop/cart.html", cart_context(request))


@require_POST
def cart_change(request, sku, action):
    product = get_object_or_404(Product, sku=sku)
    key = str(product.pk)
    cart = contents(request).copy()
    if action == "remove":
        cart.pop(key, None)
        messages.success(request, "Позиция удалена.")
    elif action in {"add", "update"}:
        form = QuantityForm(request.POST)
        destination = reverse("product", args=[sku]) if action == "add" and request.POST.get("source") == "product" else reverse("cart")
        if not form.is_valid():
            messages.error(request, "Количество должно быть положительным целым числом.")
            return redirect(destination)
        quantity = form.cleaned_data["quantity"]
        if action == "add":
            quantity += cart.get(key, 0)
        elif key not in cart:
            messages.error(request, "Этой позиции нет в корзине.")
            return redirect("cart")
        if quantity > product.stock:
            messages.error(request, f"«{product.name}»: доступно {product.stock} шт. Корзина не изменена.")
            return redirect(destination)
        cart[key] = quantity
        messages.success(request, "Товар добавлен в корзину." if action == "add" else "Количество обновлено.")
    else:
        return not_found(request)
    request.session[CART_KEY] = cart
    return redirect("cart")


@never_cache
@buyer_required
def checkout(request):
    form = CheckoutForm(request.POST if request.method == "POST" else None)
    cart = contents(request)
    if not cart:
        messages.error(request, "Корзина пуста. Добавьте товары перед оформлением.")
        return redirect("cart")
    if request.method == "POST" and form.is_valid():
        order, error = create_order(request.user, cart, form.cleaned_data)
        if order is not None:
            request.session.pop(CART_KEY, None)
            messages.success(request, "Заказ создан. Теперь его можно оплатить.")
            return redirect("order", number=order.number)
        form.add_error(None, error)
    context = cart_context(request)
    return render(request, "shop/checkout.html", {
        **context, "form": form, "quote": sign_quote(context["lines"]),
    })


@never_cache
@buyer_required
@require_safe
def order_history(request):
    return render(request, "shop/history.html", {"orders": Order.objects.filter(buyer=request.user)})


@never_cache
@login_required
@require_safe
def order_detail(request, number):
    orders = Order.objects.prefetch_related("lines")
    if not request.user.is_staff:
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    return render(request, "shop/order.html", {"order": order, "can_pay": (
        not request.user.is_staff and order.status == Order.Status.PENDING
    )})


@never_cache
@buyer_required
@require_POST
def payment(request, number):
    form = PaymentForm(request.POST)
    if not form.is_valid():
        get_object_or_404(Order, buyer=request.user, number=number)
        messages.error(request, "Выберите учебный исход оплаты: успех или отказ.")
    elif not pay_order(request.user, number, form.cleaned_data["outcome"]):
        messages.error(request, "Попытка уже завершена. Повторная оплата недоступна.")
    return redirect("order", number=number)


def forbidden(request, exception):
    return render(request, "shop/error.html", {"code": 403, "title": "Нет доступа",
        "description": "Это действие недоступно для текущего аккаунта."}, status=403)


def not_found(request, exception=None):
    return render(request, "shop/error.html", {"code": 404, "title": "Страница не найдена",
        "description": "Проверьте адрес или вернитесь в каталог."}, status=404)

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import ContactForm, PaymentForm, QuantityForm, RegistrationForm
from .models import Order, Product
from .services import create_order, pay_order, read_cart


CART_KEY = "cart"


def cart_quantities(request):
    return request.session.get(CART_KEY, {})


def cart_badge(request):
    return {"cart_count": sum(cart_quantities(request).values())}


def buyer_required(view):
    @login_required
    @wraps(view)
    def check_role(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return check_role


def catalog(request):
    return render(request, "shop/catalog.html", {"products": Product.objects.all()})


def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    remaining = max(0, product.stock - cart_quantities(request).get(str(pk), 0))
    return render(request, "shop/product.html", {"product": product, "remaining": remaining})


@never_cache
def cart_detail(request):
    return render(request, "shop/cart.html", {"cart": read_cart(cart_quantities(request))})


def change_quantity(request, pk, *, add):
    product = get_object_or_404(Product, pk=pk)
    form = QuantityForm(request.POST)
    quantities = cart_quantities(request).copy()
    key = str(pk)
    target = redirect("product", pk=pk) if add else redirect("cart")
    if not add and key not in quantities:
        messages.error(request, "Этого товара нет в корзине.")
    elif not form.is_valid():
        messages.error(request, "Количество должно быть положительным целым числом.")
    else:
        quantity = form.cleaned_data["quantity"]
        if add:
            quantity += quantities.get(key, 0)
        if quantity > product.stock:
            messages.error(request, f"Недостаточно товара «{product.name}»: остаток {product.stock} шт.")
        else:
            quantities[key] = quantity
            request.session[CART_KEY] = quantities
            messages.success(request, "Товар добавлен в корзину." if add else "Количество обновлено.")
    return target


@require_POST
def cart_add(request, pk):
    return change_quantity(request, pk, add=True)


@require_POST
def cart_update(request, pk):
    return change_quantity(request, pk, add=False)


@require_POST
def cart_remove(request, pk):
    quantities = cart_quantities(request).copy()
    if quantities.pop(str(pk), None) is None:
        messages.error(request, "Этого товара нет в корзине.")
    else:
        request.session[CART_KEY] = quantities
        messages.success(request, "Позиция удалена.")
    return redirect("cart")


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("catalog")
    next_url = request.POST.get("next", "") if request.method == "POST" else request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = ""
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid() and form.create_account():
        messages.success(request, "Аккаунт создан. Войдите, чтобы продолжить.")
        login_url = reverse("login", query={"next": next_url} if next_url else None)
        return redirect(login_url)
    return render(request, "registration/register.html", {"form": form, "next": next_url})


@never_cache
@buyer_required
@require_http_methods(["GET", "POST"])
def checkout(request):
    quantities = cart_quantities(request)
    form = ContactForm(request.POST if request.method == "POST" else None)
    error = None
    if request.method == "POST" and form.is_valid():
        order, cart, error = create_order(request.user, quantities, form.cleaned_data, request.POST.get("quote", ""))
        if order:
            request.session.pop(CART_KEY, None)
            return redirect("order", number=order.number)
    else:
        cart = read_cart(quantities)
    return render(request, "shop/checkout.html", {"cart": cart, "form": form, "quote": cart.quote(), "error": error})


@never_cache
@buyer_required
def order_history(request):
    return render(request, "shop/orders.html", {"orders": Order.objects.filter(buyer=request.user)})


@never_cache
@login_required
def order_detail(request, number):
    orders = Order.objects.prefetch_related("items")
    staff = request.user.is_staff or request.user.is_superuser
    if not staff:
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    payment_form = PaymentForm() if not staff and order.status == Order.Status.PENDING else None
    return render(request, "shop/order.html", {"order": order, "payment_form": payment_form})


@buyer_required
@require_POST
def payment(request, number):
    get_object_or_404(Order.objects.only("pk"), buyer=request.user, number=number)
    form = PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Выберите один из двух учебных исходов оплаты.")
    elif not pay_order(request.user, number, form.cleaned_data["outcome"]):
        messages.error(request, "Попытка оплаты уже выполнена. Состояние заказа не изменилось.")
    return redirect("order", number=number)

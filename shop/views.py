from functools import wraps
from uuid import uuid4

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
from django.views.decorators.http import require_POST, require_safe

from .cart import CART_KEY, can_fulfill, contents, read_lines, total_for
from .forms import MAX_LINE_QUANTITY, CheckoutForm, EmailLoginForm, PaymentForm, QuantityForm, RegistrationForm
from .models import Order, OrderLine, OrderPart, Product, User
from .services import STOCK_SHORTAGE, cancel_order, create_order, enqueue_payment, fulfill_line, sign_quote


def buyer_required(view):
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_seller:
            raise PermissionDenied("Это действие доступно только покупателю.")
        return view(request, *args, **kwargs)
    return checked


class ShopLoginView(LoginView):
    template_name = "shop/login.html"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        if self.request.user.is_authenticated and self.request.user.is_seller:
            return reverse("seller_parts")
        return super().get_default_redirect_url()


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
    return render(request, "shop/catalog.html", {"products": Product.objects.select_related("seller")})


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
        if quantity > MAX_LINE_QUANTITY:
            messages.error(request, "Достигнут предел количества для одной позиции. Корзина не изменена.")
            return redirect(destination)
        if quantity > product.available_stock:
            messages.error(request, f"«{product.name}»: доступно {product.available_stock} шт. Корзина не изменена.")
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
    shortage = False
    if request.method == "POST" and form.is_valid():
        order, error = create_order(request.user, cart, form.cleaned_data)
        if order is not None:
            request.session.pop(CART_KEY, None)
            messages.success(request, "Заказ создан. Теперь его можно оплатить.")
            return redirect("order", number=order.number)
        form.add_error(None, error)
        shortage = error == STOCK_SHORTAGE
    context = cart_context(request)
    response = render(request, "shop/checkout.html", {
        **context, "form": form, "quote": sign_quote(context["lines"]),
    })
    if shortage:
        response.headers["X-Checkout-Result"] = "insufficient-stock"
    return response


@never_cache
@buyer_required
@require_safe
def order_history(request):
    orders = Order.objects.filter(buyer=request.user).prefetch_related("lines")
    return render(request, "shop/history.html", {"orders": orders})


@never_cache
@login_required
@require_safe
def order_detail(request, number):
    if request.user.is_seller and not request.user.is_staff:
        raise PermissionDenied
    orders = Order.objects.prefetch_related("lines", "parts__lines", "payment_events")
    if not request.user.is_staff:
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    return render(request, "shop/order.html", {
        "order": order,
        "can_cancel": order.status == Order.Status.PENDING,
        "can_pay": not (request.user.is_staff or request.user.is_seller) and order.status == Order.Status.PENDING,
        "can_fulfill": request.user.is_staff and order.status == Order.Status.PAID,
        "processing": order.status == Order.Status.PROCESSING,
        "event_id": uuid4(),
    })


@never_cache
@buyer_required
@require_POST
def payment(request, number):
    form = PaymentForm(request.POST)
    if not form.is_valid():
        get_object_or_404(Order, buyer=request.user, number=number)
        messages.error(request, "Проверьте учебный исход оплаты и идентификатор события.")
    else:
        result = enqueue_payment(number, form.cleaned_data["event_id"] or uuid4(),
                                 form.cleaned_data["outcome"], buyer=request.user)
        if result == "conflict":
            messages.error(request, "Идентификатор события уже использован с другими данными.")
        elif result != "queued":
            messages.info(request, "Заявка уже принята или оплата закрыта. Повторная оплата недоступна.")
    return redirect("order", number=number)


@login_required
@require_POST
def cancellation(request, number):
    if request.user.is_seller and not request.user.is_staff:
        raise PermissionDenied
    if cancel_order(request.user, number):
        messages.success(request, "Заказ отменён, резерв освобождён.")
    else:
        messages.error(request, "Отменить можно только заказ, ожидающий оплаты.")
    return redirect("order", number=number)


@login_required
@require_POST
def line_action(request, number, line_id, action):
    if not request.user.is_staff:
        raise PermissionDenied
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Количество должно быть положительным целым числом.")
    else:
        error = fulfill_line(number, line_id, action, form.cleaned_data["quantity"])
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Отгрузка учтена." if action == "ship" else "Возврат учтён.")
    return redirect("order", number=number)


def seller_required(view):
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        if not request.user.is_seller or request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return checked


def own_parts(request):
    return OrderPart.objects.filter(seller=request.user.seller_profile).select_related("order").prefetch_related("lines")


@never_cache
@seller_required
@require_safe
def seller_parts(request):
    return render(request, "shop/seller_parts.html", {"parts": own_parts(request).order_by("-order__created_at", "-pk")})


@never_cache
@seller_required
@require_safe
def seller_part(request, number):
    part = get_object_or_404(own_parts(request), number=number)
    return render(request, "shop/seller_part.html", {
        "part": part, "can_fulfill": part.order.status == Order.Status.PAID, "seller_mode": True,
    })


@seller_required
@require_POST
def seller_line_action(request, number, line_id, action):
    seller = request.user.seller_profile
    get_object_or_404(OrderLine.objects.filter(part__seller=seller, part__number=number), pk=line_id)
    form = QuantityForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Количество должно быть положительным целым числом.")
    else:
        error = fulfill_line(number, line_id, action, form.cleaned_data["quantity"], seller=seller)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Отгрузка учтена." if action == "ship" else "Возврат учтён.")
    return redirect("seller_part", number=number)


def forbidden(request, exception):
    return render(request, "shop/error.html", {"code": 403, "title": "Нет доступа",
        "description": "Это действие недоступно для текущего аккаунта."}, status=403)


def not_found(request, exception=None):
    return render(request, "shop/error.html", {"code": 404, "title": "Страница не найдена",
        "description": "Проверьте адрес или вернитесь в каталог."}, status=404)

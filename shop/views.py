from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import ContactForm, FulfillmentForm, NotificationForm, PaymentForm, QuantityForm, RegistrationForm
from .models import Order, OrderItem, OrderPart, Product
from .services import cancel_order, create_order, enqueue_payment, fulfill_item, fulfill_seller_item, read_cart


CART_KEY = "cart"


def cart_quantities(request):
    return request.session.get(CART_KEY, {})


def cart_badge(request):
    return {"cart_count": sum(cart_quantities(request).values())}


def buyer_required(view):
    @login_required
    @wraps(view)
    def check_role(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_superuser or hasattr(request.user, "seller_profile"):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return check_role


def seller_required(view):
    @login_required
    @wraps(view)
    def check_role(request, *args, **kwargs):
        if request.user.is_staff or request.user.is_superuser or not hasattr(request.user, "seller_profile"):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return check_role


def catalog(request):
    return render(request, "shop/catalog.html", {"products": Product.objects.select_related("seller")})


def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("seller"), pk=pk)
    remaining = max(0, product.available - cart_quantities(request).get(str(pk), 0))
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
        if quantity > product.available:
            messages.error(request, f"Недостаточно товара «{product.name}»: доступно {product.available} шт.")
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
    unavailable = bool(error and not cart.ready)
    return render(request, "shop/checkout.html", {
        "cart": cart, "form": form, "quote": cart.quote(), "error": error, "unavailable": unavailable,
    }, status=409 if unavailable else 200)


@never_cache
@buyer_required
def order_history(request):
    orders = Order.objects.filter(buyer=request.user).prefetch_related("items__part")
    return render(request, "shop/orders.html", {"orders": orders})


@never_cache
@login_required
def order_detail(request, number):
    orders = Order.objects.prefetch_related("items", "parts__items")
    staff = request.user.is_staff or request.user.is_superuser
    if not staff:
        if hasattr(request.user, "seller_profile"):
            raise PermissionDenied
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    pending = order.status == Order.Status.PENDING
    processing = order.status == Order.Status.PROCESSING
    event = order.payment_events.filter(applied=True).first() or order.payment_events.filter(queued=True).first()
    notification = None if staff else NotificationForm(
        auto_id="notification_%s", initial={"identifier": event.pk, "outcome": event.outcome} if event else None,
    )
    return render(request, "shop/order.html", {
        "order": order, "payment_form": PaymentForm() if not staff and pending else None,
        "notification_form": notification, "payment_event": event, "can_cancel": pending,
        "can_fulfill": staff and order.status == Order.Status.PAID, "staff": staff, "processing": processing,
    })


@never_cache
@login_required
@require_http_methods(["GET"])
def payment_status(request, number):
    orders = Order.objects.only("status")
    if not (request.user.is_staff or request.user.is_superuser):
        if hasattr(request.user, "seller_profile"):
            raise PermissionDenied
        orders = orders.filter(buyer=request.user)
    order = get_object_or_404(orders, number=number)
    return JsonResponse({"processing": order.status == Order.Status.PROCESSING})


def show_delivery_result(request, result):
    if result == "queued":
        messages.success(request, "Учебное уведомление принято в обработку.")
    elif result == "duplicate":
        messages.info(request, "Повтор уведомления: заказ, оплата и склад не изменились.")
    elif result == "conflict":
        messages.error(request, "Конфликт: идентификатор уже связан с другим заказом или исходом.")
    else:
        messages.info(request, "Заявка уже подана или оплата закрыта. Заказ, оплата и склад не изменились.")


@buyer_required
@require_POST
def payment(request, number):
    get_object_or_404(Order.objects.only("pk"), buyer=request.user, number=number)
    form = PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Выберите один из двух учебных исходов оплаты.")
    else:
        show_delivery_result(request, enqueue_payment(request.user, number, form.cleaned_data["outcome"]))
    return redirect("order", number=number)


@buyer_required
@require_POST
def payment_notification(request, number):
    get_object_or_404(Order.objects.only("pk"), buyer=request.user, number=number)
    form = NotificationForm(request.POST)
    if form.is_valid():
        show_delivery_result(request, enqueue_payment(request.user, number, **form.cleaned_data))
    else:
        messages.error(request, "Укажите идентификатор (до 100 символов) и один из двух учебных исходов.")
    return redirect("order", number=number)


@login_required
@require_POST
def cancellation(request, number):
    if not (request.user.is_staff or request.user.is_superuser) and hasattr(request.user, "seller_profile"):
        raise PermissionDenied
    if cancel_order(request.user, number):
        messages.success(request, "Заказ отменён, резерв освобождён.")
    else:
        messages.error(request, "Отменить заказ можно только до подачи заявки на оплату.")
    return redirect("order", number=number)


@login_required
@require_POST
def fulfillment(request, number, item_pk):
    if not (request.user.is_staff or request.user.is_superuser):
        raise PermissionDenied
    form = FulfillmentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Укажите положительное целое количество и допустимое действие.")
    else:
        error = fulfill_item(number, item_pk, **form.cleaned_data)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Отгрузка зарегистрирована." if form.cleaned_data["operation"] == "ship" else "Возврат зарегистрирован.")
    return redirect("order", number=number)


@never_cache
@seller_required
def seller_parts(request):
    parts = OrderPart.objects.filter(seller=request.user.seller_profile).select_related("order").prefetch_related("items")
    return render(request, "shop/seller_parts.html", {"parts": parts.order_by("-order__created_at", "-pk")})


@never_cache
@seller_required
def seller_part(request, number):
    parts = OrderPart.objects.filter(seller=request.user.seller_profile).select_related("order").prefetch_related("items")
    part = get_object_or_404(parts, number=number)
    return render(request, "shop/seller_part.html", {"part": part, "can_fulfill": part.order.status == Order.Status.PAID})


@seller_required
@require_POST
def seller_fulfillment(request, number, item_pk):
    seller = request.user.seller_profile
    part = get_object_or_404(OrderPart.objects.only("pk"), seller=seller, number=number)
    get_object_or_404(OrderItem.objects.only("pk"), part=part, pk=item_pk)
    form = FulfillmentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Укажите положительное целое количество и допустимое действие.")
    else:
        error = fulfill_seller_item(seller, number, item_pk, **form.cleaned_data)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Отгрузка зарегистрирована." if form.cleaned_data["operation"] == "ship" else "Возврат зарегистрирован.")
    return redirect("seller_part", number=number)

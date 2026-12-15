from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .cart import ZERO, can_fulfill, read_lines, total_for
from .models import Order, OrderLine, PaymentEvent, Product

QUOTE_SALT = "shop.checkout.v1"


def quote_contents(lines):
    return [[line.product.pk, line.quantity, format(line.product.price, ".2f")] for line in lines]


def sign_quote(lines):
    return signing.dumps(quote_contents(lines), salt=QUOTE_SALT)


@transaction.atomic
def create_order(buyer, cart, data):
    lines = read_lines(cart, lock=True)
    if not can_fulfill(cart, lines):
        return None, "В корзине нет доступного количества для всех позиций. Проверьте остатки в корзине."

    try:
        presented = signing.loads(data["quote"], salt=QUOTE_SALT)
    except signing.BadSignature:
        presented = None
    if presented != quote_contents(lines):
        return None, "Состав или цены изменились. Проверьте актуальную сумму и подтвердите заказ ещё раз."

    order = Order.objects.create(
        buyer=buyer, recipient=data["recipient"], phone=data["phone"],
        address=data["address"], total=total_for(lines),
    )
    OrderLine.objects.bulk_create([
        OrderLine(order=order, product=line.product, sku=line.product.sku, name=line.product.name,
                  quantity=line.quantity, unit_price=line.product.price)
        for line in lines
    ])
    for line in lines:
        line.product.reserved += line.quantity
    Product.objects.bulk_update([line.product for line in lines], ["reserved"])
    return order, None


def release_reservation(order, *, consume=False):
    lines = list(order.lines.all())
    products = {
        product.pk: product for product in Product.objects.select_for_update()
        .filter(pk__in=[line.product_id for line in lines]).order_by("pk")
    }
    for line in lines:
        product = products[line.product_id]
        product.reserved -= line.quantity
        if consume:
            product.stock -= line.quantity
    Product.objects.bulk_update(products.values(), ["stock", "reserved"] if consume else ["reserved"])


@transaction.atomic
def deliver_payment(number, event_id, outcome, *, buyer=None):
    if outcome not in PaymentEvent.Outcome.values:
        raise ValueError("Unknown payment outcome")
    if buyer is None:
        known = PaymentEvent.objects.select_related("order").filter(event_id=event_id).first()
        if known is not None:
            return "duplicate" if known.order.number == number and known.outcome == outcome else "conflict"
    orders = Order.objects.select_for_update()
    if buyer is not None:
        orders = orders.filter(buyer=buyer)
    order = get_object_or_404(orders, number=number)
    if buyer is not None and order.status != Order.Status.PENDING:
        return "closed"
    event, created = PaymentEvent.objects.get_or_create(
        event_id=event_id, defaults={"order": order, "outcome": outcome},
    )
    if not created:
        return "duplicate" if event.order_id == order.pk and event.outcome == outcome else "conflict"
    if order.status != Order.Status.PENDING:
        return "closed"

    success = outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    order.failure = "" if success else Order.Failure.DECLINED
    order.status = Order.Status.PAID if success else Order.Status.FAILED
    order.paid_amount = order.total if success else ZERO
    order.save(update_fields=["failure", "status", "paid_amount"])
    return "applied"


@transaction.atomic
def cancel_order(actor, number):
    orders = Order.objects.select_for_update()
    if not actor.is_staff:
        orders = orders.filter(buyer=actor)
    order = get_object_or_404(orders, number=number)
    if order.status != Order.Status.PENDING:
        return False
    release_reservation(order)
    order.status = Order.Status.CANCELLED
    order.cancellation = Order.Cancellation.REQUESTED
    order.save(update_fields=["status", "cancellation"])
    return True


@transaction.atomic
def fulfill_line(number, line_id, action, quantity):
    order = get_object_or_404(Order.objects.select_for_update(), number=number)
    line = get_object_or_404(order.lines, pk=line_id)
    if order.status != Order.Status.PAID:
        return "Действие доступно только после подтверждения оплаты."
    if action == "ship" and 0 < quantity <= line.quantity - line.shipped:
        line.shipped += quantity
        line.save(update_fields=["shipped"])
        return None
    if action == "return" and 0 < quantity <= line.shipped - line.returned:
        product = Product.objects.select_for_update().get(pk=line.product_id)
        product.stock += quantity
        if product.stock > 9223372036854775807:
            return "Возврат превышает допустимый физический остаток."
        product.save(update_fields=["stock"])
        line.returned += quantity
        line.save(update_fields=["returned"])
        return None
    return "Количество превышает доступное для этой операции или не является положительным."

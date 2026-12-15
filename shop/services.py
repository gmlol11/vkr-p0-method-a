from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .cart import ZERO, can_fulfill, read_lines, total_for
from .models import Order, OrderLine, OrderPart, PaymentEvent, Product, Seller

QUOTE_SALT = "shop.checkout.v1"
STOCK_SHORTAGE = "В корзине нет доступного количества для всех позиций. Проверьте остатки в корзине."


def quote_contents(lines):
    return [[line.product.pk, line.quantity, format(line.product.price, ".2f")] for line in lines]


def sign_quote(lines):
    return signing.dumps(quote_contents(lines), salt=QUOTE_SALT)


@transaction.atomic
def create_order(buyer, cart, data):
    lines = read_lines(cart, lock=True)
    if not can_fulfill(cart, lines):
        return None, STOCK_SHORTAGE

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
    sellers = Seller.objects.in_bulk({line.product.seller_id for line in lines})
    parts = OrderPart.objects.bulk_create([
        OrderPart(order=order, seller=seller, seller_code=seller.code, seller_name=seller.name, rate=seller.rate)
        for seller in sellers.values()
    ])
    parts_by_seller = {part.seller_id: part for part in parts}
    items = []
    for line in lines:
        from_w1 = min(line.product.available_w1, line.quantity)
        from_w2 = line.quantity - from_w1
        line.product.reserved += from_w1
        line.product.reserved_w2 += from_w2
        items.append(OrderLine(order=order, part=parts_by_seller[line.product.seller_id],
                               product=line.product, sku=line.product.sku, name=line.product.name,
                               quantity=line.quantity, unit_price=line.product.price, allocated_w2=from_w2))
    OrderLine.objects.bulk_create(items)
    Product.objects.bulk_update([line.product for line in lines], ["reserved", "reserved_w2"])
    return order, None


def release_reservation(order, *, consume=False):
    lines = list(order.lines.all())
    products = {
        product.pk: product for product in Product.objects.select_for_update()
        .filter(pk__in=[line.product_id for line in lines]).order_by("pk")
    }
    for line in lines:
        product = products[line.product_id]
        product.reserved -= line.allocated_w1
        product.reserved_w2 -= line.allocated_w2
        if consume:
            product.stock -= line.allocated_w1
            product.stock_w2 -= line.allocated_w2
    fields = ["reserved", "reserved_w2"]
    if consume:
        fields += ["stock", "stock_w2"]
    Product.objects.bulk_update(products.values(), fields)


@transaction.atomic
def enqueue_payment(number, event_id, outcome, *, buyer=None):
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
    pending = order.status == Order.Status.PENDING
    if buyer is not None and not pending:
        event = PaymentEvent.objects.filter(event_id=event_id, order=order).first()
        if event is not None:
            return "duplicate" if event.outcome == outcome else "conflict"
        return "closed"
    event, created = PaymentEvent.objects.get_or_create(
        event_id=event_id, defaults={"order": order, "outcome": outcome, "queued": pending},
    )
    if not created:
        return "duplicate" if event.order_id == order.pk and event.outcome == outcome else "conflict"
    if not pending:
        return "closed"
    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status"])
    return "queued"


@transaction.atomic
def process_next_payment():
    event = PaymentEvent.objects.select_for_update(skip_locked=True).filter(queued=True).order_by("pk").first()
    if event is None:
        return None
    order = Order.objects.select_for_update().get(pk=event.order_id)
    success = event.outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    order.failure = "" if success else Order.Failure.DECLINED
    order.status = Order.Status.PAID if success else Order.Status.FAILED
    order.paid_amount = order.total if success else ZERO
    order.save(update_fields=["failure", "status", "paid_amount"])
    event.queued = False
    event.save(update_fields=["queued"])
    return event.pk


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
def fulfill_line(number, line_id, action, quantity, *, seller=None):
    orders = Order.objects.select_for_update()
    if seller is None:
        order = get_object_or_404(orders, number=number)
        line = get_object_or_404(order.lines, pk=line_id)
    else:
        part = get_object_or_404(OrderPart, seller=seller, number=number)
        order = get_object_or_404(orders, pk=part.order_id)
        line = get_object_or_404(order.lines, pk=line_id, part=part)
    if order.status != Order.Status.PAID:
        return "Действие доступно только после подтверждения оплаты."
    if action == "ship" and 0 < quantity <= line.quantity - line.shipped:
        line.shipped += quantity
        line.save(update_fields=["shipped"])
        return None
    if action == "return" and 0 < quantity <= line.shipped - line.returned:
        product = Product.objects.select_for_update().get(pk=line.product_id)
        to_w1 = min(quantity, line.shipped_w1 - line.returned_w1)
        product.stock += to_w1
        product.stock_w2 += quantity - to_w1
        if max(product.stock, product.stock_w2) > 9223372036854775807:
            return "Возврат превышает допустимый физический остаток."
        product.save(update_fields=["stock", "stock_w2"])
        line.returned += quantity
        line.save(update_fields=["returned"])
        return None
    return "Количество превышает доступное для этой операции или не является положительным."

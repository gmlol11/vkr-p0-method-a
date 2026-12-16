from dataclasses import dataclass
from uuid import uuid4

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderItem, OrderPart, PaymentEvent, PaymentQueueControl, Product, Seller, ZERO


@dataclass(frozen=True)
class CartLine:
    product: Product
    quantity: int

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    @property
    def available(self):
        return self.product.available >= self.quantity


@dataclass(frozen=True)
class Cart:
    lines: list[CartLine]
    missing: bool

    @property
    def total(self):
        return sum((line.subtotal for line in self.lines), ZERO)

    @property
    def ready(self):
        return bool(self.lines) and not self.missing and all(line.available for line in self.lines)

    def quote_data(self):
        return sorted([line.product.pk, line.quantity, str(line.product.price)] for line in self.lines)

    def quote(self):
        return signing.dumps(self.quote_data(), salt="shop.checkout")

    def matches(self, quote):
        try:
            return signing.loads(quote, salt="shop.checkout") == self.quote_data()
        except signing.BadSignature:
            return False


def read_cart(quantities, *, lock=False):
    products = Product.objects.filter(pk__in=quantities)
    if lock:
        products = products.order_by("pk").select_for_update()
    else:
        products = products.select_related("seller")
    lines = [CartLine(product, quantities[str(product.pk)]) for product in products]
    return Cart(lines, missing=len(lines) != len(quantities))


@transaction.atomic
def create_order(buyer, quantities, contacts, quote):
    cart = read_cart(quantities, lock=True)
    if not cart.ready:
        return None, cart, "Нельзя оформить заказ: корзина пуста или товара недостаточно."
    if not cart.matches(quote):
        return None, cart, "Состав корзины или цены изменились. Проверьте актуальную сумму и подтвердите заказ ещё раз."

    order = Order.objects.create(buyer=buyer, total=cart.total, **contacts)
    sellers = Seller.objects.in_bulk({line.product.seller_id for line in cart.lines})
    parts = OrderPart.objects.bulk_create([
        OrderPart(order=order, seller=seller, seller_name=seller.name,
                  commission_rate=seller.commission_rate, commission_cap=seller.commission_cap)
        for seller in sellers.values()
    ])
    parts_by_seller = {part.seller_id: part for part in parts}
    items = []
    for line in cart.lines:
        from_w1 = min(line.quantity, line.product.available_w1)
        from_w2 = line.quantity - from_w1
        line.product.reserved += from_w1
        line.product.reserved_w2 += from_w2
        items.append(OrderItem(order=order, part=parts_by_seller[line.product.seller_id],
                               product=line.product, sku=line.product.sku, name=line.product.name,
                               unit_price=line.product.price, quantity=line.quantity, quantity_w2=from_w2))
    OrderItem.objects.bulk_create(items)
    Product.objects.bulk_update([line.product for line in cart.lines], ["reserved", "reserved_w2"])
    return order, cart, None


def release_reservation(order, *, consume=False):
    items = {item.product_id: item for item in order.items.all()}
    products = list(Product.objects.filter(pk__in=items).order_by("pk").select_for_update())
    for product in products:
        item = items[product.pk]
        product.reserved -= item.quantity_w1
        product.reserved_w2 -= item.quantity_w2
        if consume:
            product.stock -= item.quantity_w1
            product.stock_w2 -= item.quantity_w2
    fields = ["reserved", "reserved_w2"] + (["stock", "stock_w2"] if consume else [])
    Product.objects.bulk_update(products, fields)


@transaction.atomic
def enqueue_payment(buyer, number, outcome, *, identifier=None):
    order = get_object_or_404(Order.objects.select_for_update(), buyer=buyer, number=number)
    pending = order.status == Order.Status.PENDING
    if identifier is None and not pending:
        return "closed"

    event, created = PaymentEvent.objects.get_or_create(
        identifier=identifier if identifier is not None else str(uuid4()),
        defaults={"order": order, "outcome": outcome, "applied": False, "queued": pending},
    )
    if not created:
        if event.order_id != order.pk or event.outcome != outcome:
            return "conflict"
        return "duplicate"
    if not pending:
        return "closed"

    order.status = Order.Status.PROCESSING
    order.save(update_fields=["status"])
    return "queued"


@transaction.atomic
def process_next_payment():
    control, _ = PaymentQueueControl.objects.select_for_update().get_or_create(pk=1)
    if control.paused:
        return False
    event = PaymentEvent.objects.filter(queued=True).order_by("identifier").first()
    if not event:
        return False

    order = Order.objects.select_for_update().get(pk=event.order_id)
    success = event.outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    order.status = Order.Status.PAID if success else Order.Status.FAILED
    order.failure = "" if success else Order.Failure.DECLINED
    order.paid_amount = order.total if success else ZERO
    order.save(update_fields=["status", "failure", "paid_amount"])
    event.queued = False
    event.applied = True
    event.save(update_fields=["queued", "applied"])
    return True


@transaction.atomic
def cancel_order(actor, number):
    staff = actor.is_staff or actor.is_superuser
    orders = Order.objects.select_for_update()
    if not staff:
        orders = orders.filter(buyer=actor)
    order = get_object_or_404(orders, number=number)
    if order.status != Order.Status.PENDING:
        return False
    release_reservation(order)
    order.status = Order.Status.CANCELLED
    order.cancellation = Order.Cancellation.STAFF if staff else Order.Cancellation.BUYER
    order.save(update_fields=["status", "cancellation"])
    return True


@transaction.atomic
def fulfill_item(number, item_pk, operation, quantity):
    order = get_object_or_404(Order.objects.select_for_update(), number=number)
    item = get_object_or_404(order.items, pk=item_pk)
    return apply_fulfillment(order, item, operation, quantity)


@transaction.atomic
def fulfill_seller_item(seller, number, item_pk, operation, quantity):
    part = get_object_or_404(OrderPart, seller=seller, number=number)
    order = Order.objects.select_for_update().get(pk=part.order_id)
    item = get_object_or_404(part.items, pk=item_pk)
    return apply_fulfillment(order, item, operation, quantity)


def apply_fulfillment(order, item, operation, quantity):
    if order.status != Order.Status.PAID:
        return "Отгрузка и возврат доступны только после оплаты."
    if quantity <= 0:
        return "Введите положительное целое количество."

    if operation == "ship":
        if quantity > item.quantity - item.shipped:
            return "Нельзя отгрузить больше оплаченного, но ещё не отгруженного количества."
        from_w1 = min(quantity, item.quantity_w1 - item.shipped_w1)
        item.shipped += quantity
        item.shipped_w2 += quantity - from_w1
        item.save(update_fields=["shipped", "shipped_w2"])
    elif operation == "return":
        if quantity > item.shipped - item.returned:
            return "Нельзя вернуть больше отгруженного, но ещё не возвращённого количества."
        product = Product.objects.select_for_update().get(pk=item.product_id)
        from_w1 = min(quantity, item.shipped_w1 - item.returned_w1)
        from_w2 = quantity - from_w1
        product.stock += from_w1
        product.stock_w2 += from_w2
        product.save(update_fields=["stock", "stock_w2"])
        item.returned += quantity
        item.returned_w2 += from_w2
        item.save(update_fields=["returned", "returned_w2"])
    else:
        return "Неизвестная операция."
    return None

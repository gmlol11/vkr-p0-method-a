from dataclasses import dataclass
from uuid import uuid4

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderItem, PaymentEvent, Product, ZERO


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
    OrderItem.objects.bulk_create([
        OrderItem(order=order, product=line.product, sku=line.product.sku, name=line.product.name,
                  unit_price=line.product.price, quantity=line.quantity)
        for line in cart.lines
    ])
    for line in cart.lines:
        line.product.reserved += line.quantity
    Product.objects.bulk_update([line.product for line in cart.lines], ["reserved"])
    return order, cart, None


def release_reservation(order, *, consume=False):
    quantities = {item.product_id: item.quantity for item in order.items.all()}
    products = list(Product.objects.filter(pk__in=quantities).order_by("pk").select_for_update())
    for product in products:
        quantity = quantities[product.pk]
        product.reserved -= quantity
        if consume:
            product.stock -= quantity
    Product.objects.bulk_update(products, ["reserved", "stock"] if consume else ["reserved"])


@transaction.atomic
def deliver_payment(buyer, number, outcome, *, identifier=None):
    order = get_object_or_404(Order.objects.select_for_update(), buyer=buyer, number=number)
    pending = order.status == Order.Status.PENDING
    if identifier is None and not pending:
        return "closed"

    event, created = PaymentEvent.objects.get_or_create(
        identifier=identifier if identifier is not None else str(uuid4()),
        defaults={"order": order, "outcome": outcome, "applied": pending},
    )
    if not created:
        if event.order_id != order.pk or event.outcome != outcome:
            return "conflict"
        return "duplicate"
    if not pending:
        return "closed"

    success = outcome == PaymentEvent.Outcome.SUCCESS
    release_reservation(order, consume=success)
    order.status = Order.Status.PAID if success else Order.Status.FAILED
    order.failure = "" if success else Order.Failure.DECLINED
    order.paid_amount = order.total if success else ZERO
    order.save(update_fields=["status", "failure", "paid_amount"])
    return "applied"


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
    if order.status != Order.Status.PAID:
        return "Отгрузка и возврат доступны только после оплаты."
    if quantity <= 0:
        return "Введите положительное целое количество."

    if operation == "ship":
        if quantity > item.quantity - item.shipped:
            return "Нельзя отгрузить больше оплаченного, но ещё не отгруженного количества."
        item.shipped += quantity
        item.save(update_fields=["shipped"])
    elif operation == "return":
        if quantity > item.shipped - item.returned:
            return "Нельзя вернуть больше отгруженного, но ещё не возвращённого количества."
        product = Product.objects.select_for_update().get(pk=item.product_id)
        product.stock += quantity
        product.save(update_fields=["stock"])
        item.returned += quantity
        item.save(update_fields=["returned"])
    else:
        return "Неизвестная операция."
    return None

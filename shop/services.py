from dataclasses import dataclass

from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .models import Order, OrderItem, Product, ZERO


@dataclass(frozen=True)
class CartLine:
    product: Product
    quantity: int

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    @property
    def available(self):
        return self.product.stock >= self.quantity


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
    return order, cart, None


@transaction.atomic
def pay_order(buyer, number, outcome):
    order = get_object_or_404(Order.objects.select_for_update(), buyer=buyer, number=number)
    if order.status != Order.Status.PENDING:
        return False

    if outcome == "decline":
        order.failure = Order.Failure.DECLINED
    elif outcome == "success":
        items = list(order.items.all())
        product_ids = [item.product_id for item in items]
        products = {
            product.pk: product for product in
            Product.objects.filter(pk__in=product_ids).order_by("pk").select_for_update()
        }
        if any(products[item.product_id].stock < item.quantity for item in items):
            order.failure = Order.Failure.STOCK
        else:
            for item in items:
                products[item.product_id].stock -= item.quantity
            Product.objects.bulk_update(products.values(), ["stock"])
    else:
        raise ValueError("Unknown payment outcome")

    order.status = Order.Status.FAILED if order.failure else Order.Status.PAID
    order.paid_amount = ZERO if order.failure else order.total
    order.save(update_fields=["status", "failure", "paid_amount"])
    return True

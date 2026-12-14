from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .cart import ZERO, can_fulfill, read_lines, total_for
from .models import Order, OrderLine, Product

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
    return order, None


@transaction.atomic
def pay_order(buyer, number, outcome):
    order = get_object_or_404(Order.objects.select_for_update(), buyer=buyer, number=number)
    if order.status != Order.Status.PENDING:
        return False

    if outcome == "decline":
        failure = Order.Failure.DECLINED
    elif outcome == "success":
        failure = ""
        lines = list(order.lines.all())
        products = {
            product.pk: product for product in Product.objects.select_for_update()
            .filter(pk__in=[line.product_id for line in lines]).order_by("pk")
        }
        if any(products[line.product_id].stock < line.quantity for line in lines):
            failure = Order.Failure.STOCK
        else:
            for line in lines:
                products[line.product_id].stock -= line.quantity
            Product.objects.bulk_update(products.values(), ["stock"])
    else:
        raise ValueError("Unknown payment outcome")

    order.failure = failure
    order.status = Order.Status.FAILED if failure else Order.Status.PAID
    order.paid_amount = ZERO if failure else order.total
    order.save(update_fields=["failure", "status", "paid_amount"])
    return True

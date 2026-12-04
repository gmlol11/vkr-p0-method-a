from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404

from .cart import cart_lines, lock_products, quote_for, total_for
from .models import Order, OrderLine, Product


QUOTE_SALT = "checkout-quote"


class CheckoutRejected(Exception):
    pass


def sign_quote(buyer, lines):
    return signing.dumps([buyer.pk, quote_for(lines)], salt=QUOTE_SALT)


@transaction.atomic
def create_order(buyer, items, contacts, token):
    lines = cart_lines(items, lock=True)
    if not lines or len(lines) != len(items):
        raise CheckoutRejected("Проверьте состав корзины: в ней должны быть доступные товары.")
    if not all(0 < line.quantity and line.available for line in lines):
        raise CheckoutRejected("На складе недостаточно товара. Измените количество в корзине.")
    try:
        shown = signing.loads(token, salt=QUOTE_SALT)
    except signing.BadSignature:
        shown = None
    if shown != [buyer.pk, quote_for(lines)]:
        raise CheckoutRejected("Корзина или цены изменились. Проверьте актуальную сумму и подтвердите заказ ещё раз.")

    order = Order.objects.create(buyer=buyer, total=total_for(lines), **contacts)
    OrderLine.objects.bulk_create([
        OrderLine(order=order, product=line.product, sku=line.product.sku, name=line.product.name,
                  quantity=line.quantity, price=line.product.price)
        for line in lines
    ])
    return order


@transaction.atomic
def pay_order(buyer, number, outcome):
    order = get_object_or_404(Order.objects.select_for_update(), number=number, buyer=buyer)
    if order.status != Order.Status.PENDING:
        return False

    if outcome == "decline":
        order.failure_reason = Order.Failure.DECLINE
    elif outcome == "success":
        lines = list(order.lines.all())
        products = {product.pk: product for product in lock_products(
            Product.objects.filter(pk__in=[line.product_id for line in lines])
        )}
        if lines and all(products[line.product_id].stock >= line.quantity for line in lines):
            for line in lines:
                products[line.product_id].stock -= line.quantity
            Product.objects.bulk_update(products.values(), ["stock"])
            order.paid_amount = order.total
        else:
            order.failure_reason = Order.Failure.STOCK
    else:
        raise ValueError("Неизвестный учебный исход оплаты")

    order.status = Order.Status.FAILED if order.failure_reason else Order.Status.PAID
    order.save(update_fields=["status", "failure_reason", "paid_amount"])
    return True

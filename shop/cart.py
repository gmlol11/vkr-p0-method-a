from dataclasses import dataclass
from decimal import Decimal

from .models import Product

CART_KEY = "cart"
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class CartLine:
    product: Product
    quantity: int

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    @property
    def available(self):
        return 0 < self.quantity <= self.product.available_stock


def contents(request):
    return request.session.get(CART_KEY, {})


def cart_badge(request):
    return {"cart_count": sum(contents(request).values())}


def read_lines(cart, *, lock=False):
    products = Product.objects.filter(pk__in=cart).order_by("pk")
    if lock:
        products = products.select_for_update()
    else:
        products = products.select_related("seller")
    return [CartLine(product, cart[str(product.pk)]) for product in products]


def total_for(lines):
    return sum((line.subtotal for line in lines), ZERO)


def can_fulfill(cart, lines):
    return bool(cart) and len(cart) == len(lines) and all(line.available for line in lines)

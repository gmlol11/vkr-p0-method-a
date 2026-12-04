from dataclasses import dataclass
from decimal import Decimal

from .models import Product


SESSION_KEY = "cart"


def quantities(request):
    return request.session.get(SESSION_KEY, {})


def navigation(request):
    return {"cart_count": sum(quantities(request).values())}


@dataclass(frozen=True)
class CartLine:
    product: Product
    quantity: int

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    @property
    def available(self):
        return self.quantity <= self.product.stock


def lock_products(queryset):
    return queryset.order_by("pk").select_for_update()


def cart_lines(items, *, lock=False):
    candidates = Product.objects.filter(sku__in=items)
    products = list(lock_products(candidates) if lock else candidates)
    return [CartLine(product, items[product.sku]) for product in sorted(products, key=lambda product: product.sku)]


def total_for(lines):
    return sum((line.subtotal for line in lines), Decimal("0.00"))


def quote_for(lines):
    return [[line.product.sku, line.quantity, str(line.product.price)] for line in lines]

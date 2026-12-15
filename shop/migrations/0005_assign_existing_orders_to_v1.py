from decimal import Decimal

from django.db import migrations


def assign_v1(apps, schema_editor):
    database = schema_editor.connection.alias
    sellers = apps.get_model("shop", "Seller").objects.using(database)
    products = apps.get_model("shop", "Product").objects.using(database)
    orders = apps.get_model("shop", "Order").objects.using(database)
    parts = apps.get_model("shop", "OrderPart").objects.using(database)
    items = apps.get_model("shop", "OrderItem").objects.using(database)
    seller = sellers.create(code="V1", name="Бумага", commission_rate=Decimal("10.00"))
    products.update(seller_id=seller.pk)
    for order_id in orders.values_list("pk", flat=True).iterator(chunk_size=250):
        part = parts.create(order_id=order_id, seller_id=seller.pk, seller_name=seller.name,
                            commission_rate=seller.commission_rate)
        items.filter(order_id=order_id).update(part_id=part.pk)


class Migration(migrations.Migration):
    dependencies = [("shop", "0004_seller_order_parts")]
    operations = [migrations.RunPython(assign_v1)]

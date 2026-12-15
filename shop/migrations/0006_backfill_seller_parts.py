from decimal import Decimal

from django.db import migrations


def backfill(apps, schema_editor):
    database = schema_editor.connection.alias
    seller, _ = apps.get_model("shop", "Seller").objects.using(database).get_or_create(
        code="V1", defaults={"name": "Бумага", "rate": Decimal("10.00")},
    )
    apps.get_model("shop", "Product").objects.using(database).filter(seller__isnull=True).update(seller_id=seller.pk)
    orders = apps.get_model("shop", "Order").objects.using(database).order_by("pk")
    parts = apps.get_model("shop", "OrderPart").objects.using(database)
    lines = apps.get_model("shop", "OrderLine").objects.using(database)
    for order_id in orders.values_list("pk", flat=True).iterator():
        part = parts.create(order_id=order_id, seller_id=seller.pk, seller_code="V1", seller_name="Бумага", rate=Decimal("10.00"))
        lines.filter(order_id=order_id, part__isnull=True).update(part_id=part.pk)


class Migration(migrations.Migration):
    dependencies = [("shop", "0005_seller_parts")]
    operations = [migrations.RunPython(backfill)]

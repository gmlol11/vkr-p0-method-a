from django.db import migrations


def reserve_pending_orders(apps, schema_editor):
    database = schema_editor.connection.alias
    orders = apps.get_model("shop", "Order").objects.using(database)
    lines = apps.get_model("shop", "OrderLine").objects.using(database)
    catalog = apps.get_model("shop", "Product").objects.using(database)
    products = catalog.in_bulk()
    pending = orders.filter(status="pending_payment").order_by("created_at", "pk")
    for order in pending.iterator():
        items = list(lines.filter(order_id=order.pk))
        if not items or any(products[item.product_id].stock - products[item.product_id].reserved < item.quantity
                            for item in items):
            order.status = "cancelled"
            order.cancellation = "migration_stock"
            order.save(using=database, update_fields=["status", "cancellation"])
            continue
        for item in items:
            products[item.product_id].reserved += item.quantity
    catalog.bulk_update(products.values(), ["reserved"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("shop", "0002_reservations")]
    operations = [migrations.RunPython(reserve_pending_orders)]

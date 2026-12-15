import django.db.models.deletion
from django.db import migrations, models


def reserve_pending_orders(apps, schema_editor):
    database = schema_editor.connection.alias
    orders = apps.get_model("shop", "Order").objects.using(database)
    products = apps.get_model("shop", "Product").objects.using(database)
    warehouse = products.in_bulk()
    pending = orders.filter(status="pending_payment").order_by("created_at", "pk").prefetch_related("items")
    for order in pending.iterator(chunk_size=250):
        lines = [(warehouse[item.product_id], item.quantity) for item in order.items.all()]
        if not lines or any(product.stock - product.reserved < quantity for product, quantity in lines):
            orders.filter(pk=order.pk).update(status="cancelled", cancellation="migration_stock", paid_amount=0)
        else:
            for product, quantity in lines:
                product.reserved += quantity
            products.bulk_update([product for product, quantity in lines], ["reserved"])


class Migration(migrations.Migration):
    dependencies = [("shop", "0001_initial")]

    operations = [
        migrations.AlterField("product", "stock", models.PositiveBigIntegerField(verbose_name="Физическое наличие")),
        migrations.AddField("product", "reserved", models.PositiveBigIntegerField(default=0, editable=False, verbose_name="Резерв")),
        migrations.AddConstraint("product", models.CheckConstraint(condition=models.Q(stock__gte=models.F("reserved")), name="product_reserve_within_stock")),
        migrations.AlterField("order", "status", models.CharField(
            choices=[("pending_payment", "Ожидает оплаты"), ("paid", "Оплачен"), ("payment_failed", "Ошибка оплаты"), ("cancelled", "Отменён")],
            default="pending_payment", max_length=20, verbose_name="Состояние",
        )),
        migrations.AddField("order", "cancellation", models.CharField(
            blank=True, max_length=20, verbose_name="Причина отмены",
            choices=[("buyer", "Отменил покупатель"), ("staff", "Отменил сотрудник"), ("migration_stock", "Не хватило товара при переходе")],
        )),
        migrations.AddField("orderitem", "shipped", models.PositiveIntegerField(default=0, editable=False, verbose_name="Отгружено")),
        migrations.AddField("orderitem", "returned", models.PositiveIntegerField(default=0, editable=False, verbose_name="Возвращено")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(shipped__lte=models.F("quantity")), name="order_item_shipped_within_quantity")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(returned__lte=models.F("shipped")), name="order_item_returned_within_shipped")),
        migrations.CreateModel(
            name="PaymentEvent",
            fields=[
                ("identifier", models.CharField(max_length=100, primary_key=True, serialize=False)),
                ("outcome", models.CharField(choices=[("success", "Успех"), ("decline", "Отказ")], max_length=7)),
                ("applied", models.BooleanField()),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payment_events", to="shop.order")),
            ],
        ),
        migrations.RunPython(reserve_pending_orders),
    ]

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0001_initial")]
    operations = [
        migrations.AlterField("product", "stock", models.PositiveBigIntegerField("Физическое наличие")),
        migrations.AddField("product", "reserved", models.PositiveBigIntegerField("Резерв", default=0, editable=False)),
        migrations.AddConstraint("product", models.CheckConstraint(
            condition=models.Q(stock__gte=models.F("reserved")), name="shop_stock_covers_reserve",
        )),
        migrations.AlterField("order", "status", models.CharField(
            "Состояние", max_length=20, default="pending_payment", choices=[
                ("pending_payment", "Ожидает оплаты"), ("paid", "Оплачен"),
                ("payment_failed", "Ошибка оплаты"), ("cancelled", "Отменён"),
            ],
        )),
        migrations.AddField("order", "cancellation", models.CharField(
            "Причина отмены", max_length=24, blank=True, choices=[
                ("requested", "Отмена покупателем или сотрудником"),
                ("migration_stock", "Не хватило товара при переходе"),
            ],
        )),
        migrations.AddField("orderline", "shipped", models.PositiveIntegerField("Отгружено", default=0)),
        migrations.AddField("orderline", "returned", models.PositiveIntegerField("Возвращено", default=0)),
        migrations.AddConstraint("orderline", models.CheckConstraint(
            condition=models.Q(quantity__gte=models.F("shipped")), name="shop_line_shipped_limit",
        )),
        migrations.AddConstraint("orderline", models.CheckConstraint(
            condition=models.Q(shipped__gte=models.F("returned")), name="shop_line_returned_limit",
        )),
        migrations.CreateModel(
            name="PaymentEvent",
            fields=[
                ("event_id", models.UUIDField(primary_key=True, editable=False, serialize=False)),
                ("outcome", models.CharField(max_length=7, choices=[("success", "Успех"), ("decline", "Отказ")])),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                            related_name="payment_events", to="shop.order")),
            ],
        ),
    ]

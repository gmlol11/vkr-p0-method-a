from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0003_reserve_pending_orders")]
    operations = [
        migrations.AlterField("product", "stock", models.PositiveBigIntegerField("W1 · Физическое наличие")),
        migrations.AlterField("product", "reserved", models.PositiveBigIntegerField("W1 · Резерв", default=0, editable=False)),
        migrations.AddField("product", "stock_w2", models.PositiveBigIntegerField("W2 · Физическое наличие", default=0)),
        migrations.AddField("product", "reserved_w2", models.PositiveBigIntegerField("W2 · Резерв", default=0, editable=False)),
        migrations.AddConstraint("product", models.CheckConstraint(
            condition=models.Q(stock_w2__gte=models.F("reserved_w2")), name="shop_w2_stock_covers_reserve",
        )),
        migrations.AddField("orderline", "allocated_w2", models.PositiveIntegerField("Распределено на W2", default=0, editable=False)),
        migrations.AddConstraint("orderline", models.CheckConstraint(
            condition=models.Q(quantity__gte=models.F("allocated_w2")), name="shop_line_w2_limit",
        )),
        migrations.AlterField("order", "status", models.CharField(
            "Состояние", max_length=20, default="pending_payment", choices=[
                ("pending_payment", "Ожидает оплаты"), ("payment_processing", "Ожидает подтверждения оплаты"),
                ("paid", "Оплачен"), ("payment_failed", "Ошибка оплаты"), ("cancelled", "Отменён"),
            ],
        )),
        migrations.AddField("paymentevent", "queued", models.BooleanField(default=False, db_index=True)),
        migrations.AddConstraint("paymentevent", models.UniqueConstraint(
            fields=("order",), condition=models.Q(queued=True), name="shop_one_queued_payment_per_order",
        )),
    ]

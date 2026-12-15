from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0002_reservation_and_fulfillment")]

    operations = [
        migrations.AlterField("product", "stock", models.PositiveBigIntegerField(verbose_name="Физическое наличие W1")),
        migrations.AlterField("product", "reserved", models.PositiveBigIntegerField(default=0, editable=False, verbose_name="Резерв W1")),
        migrations.AddField("product", "stock_w2", models.PositiveBigIntegerField(default=0, verbose_name="Физическое наличие W2")),
        migrations.AddField("product", "reserved_w2", models.PositiveBigIntegerField(default=0, editable=False, verbose_name="Резерв W2")),
        migrations.AddConstraint("product", models.CheckConstraint(condition=models.Q(stock_w2__gte=models.F("reserved_w2")), name="product_reserve_w2_within_stock")),
        migrations.AddField("orderitem", "quantity_w2", models.PositiveIntegerField(default=0, editable=False, verbose_name="Выделено W2")),
        migrations.AddField("orderitem", "shipped_w2", models.PositiveIntegerField(default=0, editable=False, verbose_name="Отгружено W2")),
        migrations.AddField("orderitem", "returned_w2", models.PositiveIntegerField(default=0, editable=False, verbose_name="Возвращено W2")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(quantity_w2__lte=models.F("quantity")), name="order_item_w2_quantity_bound")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(quantity_w2__gte=models.F("shipped_w2"), shipped__gte=models.F("shipped_w2")), name="order_item_w2_shipped_bound")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(shipped_w2__gte=models.F("returned_w2"), returned__gte=models.F("returned_w2")), name="order_item_w2_returned_bound")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(shipped__lte=models.F("quantity") - models.F("quantity_w2") + models.F("shipped_w2")), name="order_item_w1_shipped_bound")),
        migrations.AddConstraint("orderitem", models.CheckConstraint(condition=models.Q(returned__lte=models.F("shipped") - models.F("shipped_w2") + models.F("returned_w2")), name="order_item_w1_returned_bound")),
        migrations.AlterField("order", "status", models.CharField(
            choices=[("pending_payment", "Ожидает оплаты"), ("payment_processing", "Ожидает подтверждения оплаты"),
                     ("paid", "Оплачен"), ("payment_failed", "Ошибка оплаты"), ("cancelled", "Отменён")],
            default="pending_payment", max_length=20, verbose_name="Состояние",
        )),
        migrations.AddField("paymentevent", "queued", models.BooleanField(db_index=True, default=False)),
        migrations.CreateModel(
            name="PaymentQueueControl",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("paused", models.BooleanField(default=False)),
            ],
        ),
    ]

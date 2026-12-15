import uuid
from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0003_two_warehouses_and_payment_queue")]

    operations = [
        migrations.CreateModel(
            name="Seller",
            fields=[
                ("code", models.CharField(max_length=20, primary_key=True, serialize=False, verbose_name="Код продавца")),
                ("name", models.CharField(max_length=200, verbose_name="Название")),
                ("commission_rate", models.DecimalField(decimal_places=2, max_digits=5, verbose_name="Комиссия, %", validators=[django.core.validators.MinValueValidator(Decimal("0.00")), django.core.validators.MaxValueValidator(Decimal("100.00"))])),
                ("account", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="seller_profile", to="shop.user", verbose_name="Аккаунт")),
            ],
            options={"ordering": ["code"], "verbose_name": "продавец", "verbose_name_plural": "продавцы",
                     "constraints": [models.CheckConstraint(condition=models.Q(commission_rate__gte=0, commission_rate__lte=100), name="seller_commission_rate_bounds")]},
        ),
        migrations.CreateModel(
            name="OrderPart",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.UUIDField(default=uuid.uuid4, editable=False, unique=True, verbose_name="Номер части")),
                ("seller_name", models.CharField(max_length=200, verbose_name="Сохранённое название продавца")),
                ("commission_rate", models.DecimalField(decimal_places=2, max_digits=5, verbose_name="Сохранённая комиссия, %")),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="parts", to="shop.order")),
                ("seller", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="parts", to="shop.seller", verbose_name="Продавец")),
            ],
            options={"ordering": ["seller_id", "pk"], "verbose_name": "часть заказа", "verbose_name_plural": "части заказов",
                     "constraints": [models.UniqueConstraint(fields=("order", "seller"), name="order_single_part_per_seller")]},
        ),
        migrations.AddField("product", "seller", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="shop.seller", verbose_name="Продавец")),
        migrations.AddField("orderitem", "part", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="items", to="shop.orderpart")),
    ]

import uuid
from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0004_two_warehouses")]
    operations = [
        migrations.CreateModel(
            name="Seller",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32, unique=True, verbose_name="Код")),
                ("name", models.CharField(max_length=200, verbose_name="Название")),
                ("rate", models.DecimalField(decimal_places=2, max_digits=5, verbose_name="Ставка комиссии, %", validators=[
                    django.core.validators.MinValueValidator(Decimal("0")), django.core.validators.MaxValueValidator(Decimal("100")),
                ])),
                ("account", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="seller_profile", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("code",), "verbose_name": "продавец", "verbose_name_plural": "продавцы",
                     "constraints": [models.CheckConstraint(condition=models.Q(rate__gte=0, rate__lte=100), name="shop_seller_rate_range")]},
        ),
        migrations.CreateModel(
            name="OrderPart",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("seller_code", models.CharField(max_length=32)),
                ("seller_name", models.CharField(max_length=200)),
                ("rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("order", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="parts", to="shop.order")),
                ("seller", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="shop.seller")),
            ],
            options={"ordering": ("seller_code", "pk"), "constraints": [
                models.UniqueConstraint(fields=("order", "seller"), name="shop_one_part_per_seller"),
            ]},
        ),
        migrations.AddField("product", "seller", models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT,
                                                                    to="shop.seller", verbose_name="Продавец")),
        migrations.AddField("orderline", "part", models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE,
                                                                   related_name="lines", to="shop.orderpart")),
    ]

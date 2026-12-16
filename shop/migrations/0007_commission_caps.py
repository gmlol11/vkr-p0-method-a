from decimal import Decimal

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0006_require_seller_order_parts")]

    operations = [
        migrations.AddField(
            model_name="seller",
            name="commission_cap",
            field=models.DecimalField(
                "Предел комиссии, ₽", max_digits=8, decimal_places=2, null=True, blank=True,
                validators=[django.core.validators.MinValueValidator(Decimal("0.00")),
                            django.core.validators.MaxValueValidator(Decimal("999999.99"))],
                help_text="От 0,00 до 999 999,99 ₽. Пустое поле — без предела.",
            ),
        ),
        migrations.AddField(
            model_name="orderpart",
            name="commission_cap",
            field=models.DecimalField("Сохранённый предел комиссии, ₽", max_digits=8, decimal_places=2,
                                      null=True, blank=True, editable=False),
        ),
        migrations.AddConstraint(
            model_name="seller",
            constraint=models.CheckConstraint(
                condition=models.Q(commission_cap__isnull=True) |
                models.Q(commission_cap__gte=0, commission_cap__lte=Decimal("999999.99")),
                name="seller_commission_cap_bounds",
            ),
        ),
        migrations.AddConstraint(
            model_name="orderpart",
            constraint=models.CheckConstraint(
                condition=models.Q(commission_cap__isnull=True) |
                models.Q(commission_cap__gte=0, commission_cap__lte=Decimal("999999.99")),
                name="order_part_commission_cap_bounds",
            ),
        ),
    ]

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0006_require_seller_order_parts")]

    operations = [
        migrations.AddField(
            model_name="orderpart",
            name="commission_cap",
            field=models.DecimalField("Сохранённый предел комиссии, ₽", max_digits=8, decimal_places=2,
                                      null=True, blank=True, editable=False),
        ),
        migrations.AddField(
            model_name="seller",
            name="commission_cap",
            field=models.DecimalField(
                "Предел комиссии, ₽", max_digits=8, decimal_places=2, null=True, blank=True,
                validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("999999.99"))],
                help_text="От 0,00 до 999 999,99 ₽, не более двух знаков после запятой. Пусто — без предела.",
            ),
        ),
        migrations.AddConstraint(
            model_name="orderpart",
            constraint=models.CheckConstraint(condition=models.Q(commission_cap__isnull=True) | models.Q(
                commission_cap__gte=Decimal("0.00"), commission_cap__lte=Decimal("999999.99")),
                name="part_commission_cap_bounds"),
        ),
        migrations.AddConstraint(
            model_name="seller",
            constraint=models.CheckConstraint(condition=models.Q(commission_cap__isnull=True) | models.Q(
                commission_cap__gte=Decimal("0.00"), commission_cap__lte=Decimal("999999.99")),
                name="seller_commission_cap_bounds"),
        ),
    ]

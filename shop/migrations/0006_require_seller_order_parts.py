import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0005_assign_existing_orders_to_v1")]

    operations = [
        migrations.AlterField("product", "seller", models.ForeignKey(default="V1", on_delete=django.db.models.deletion.PROTECT, to="shop.seller", verbose_name="Продавец")),
        migrations.AlterField("orderitem", "part", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="shop.orderpart")),
    ]

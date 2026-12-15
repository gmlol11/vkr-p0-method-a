import json
from decimal import Decimal
from pathlib import Path
from shutil import copyfile

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.demo_sellers import prepare_demo_sellers
from shop.models import Order, PaymentQueueControl, Product, Seller, User


class Command(BaseCommand):
    help = "Загрузить F0. Флаг --reset удаляет текущие товары, заказы, аккаунты и сессии."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Вернуть учебную базу к F0 (с потерей текущих данных).")
        parser.add_argument("--two-warehouses", action="store_true", help="Загрузить функциональную раскладку P2 по двум складам.")
        parser.add_argument("--mixed-sellers", action="store_true", help="Загрузить учебных продавцов V1/V2 и смешанный каталог P3.")

    @transaction.atomic
    def handle(self, *args, **options):
        fixture = json.loads((settings.BASE_DIR / "F0.json").read_text(encoding="utf-8"))
        if fixture["id"] != "F0" or fixture["currency"] != "RUB" or fixture["orders"]:
            raise CommandError("Ожидается исходный набор F0 в RUB без заказов.")
        if not options["reset"] and (Product.objects.exists() or User.objects.exists() or Order.objects.exists()):
            raise CommandError("База не пуста. Для намеренного сброса используйте load_f0 --reset.")

        for entry in fixture["products"]:
            if not (settings.BASE_DIR / entry["image"]).is_file():
                raise CommandError(f"Нет изображения: {entry['image']}")

        Session.objects.all().delete()
        if options["reset"]:
            Order.objects.all().delete()
            Product.objects.all().delete()
            Seller.objects.all().delete()
            User.objects.all().delete()
            PaymentQueueControl.objects.all().delete()

        mixed = options["mixed_sellers"]
        prepare_demo_sellers(mixed=mixed, accounts=mixed)
        second_warehouse = {"P-A": 3, "P-B": 2}
        for entry in fixture["products"]:
            relative_path = Path("f0") / Path(entry["image"]).name
            target = settings.MEDIA_ROOT / relative_path
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(settings.BASE_DIR / entry["image"], target)
            stock_w2 = second_warehouse.get(entry["sku"], 0) if options["two_warehouses"] else 0
            Product.objects.create(sku=entry["sku"], name=entry["name"], description=entry["description"],
                                   image=relative_path.as_posix(), stock=entry["stock"] - stock_w2, stock_w2=stock_w2,
                                   seller_id="V2" if mixed and entry["sku"] in {"P-B", "P-D"} else "V1",
                                   price=Decimal(entry["unit_price_minor"]).scaleb(-2))
        for entry in fixture["users"]:
            create = User.objects.create_superuser if entry["role"] == "admin" else User.objects.create_user
            create(email=entry["email"], password=entry["password"])

        self.stdout.write(self.style.SUCCESS("F0 загружен: 4 товара, 2 покупателя, 1 администратор, 0 заказов."))
        if mixed:
            self.stdout.write(self.style.SUCCESS("Загружены продавцы V1 и V2 с учебными кабинетами."))

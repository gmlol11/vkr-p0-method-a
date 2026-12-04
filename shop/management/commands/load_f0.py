import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import Order, Product, User


class Command(BaseCommand):
    help = "Загрузить F0 в пустую БД или явно сбросить магазин до F0 (--reset)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Удалить заказы, товары, аккаунты и сессии.")

    @transaction.atomic
    def handle(self, *args, reset, **options):
        fixture = json.loads((settings.BASE_DIR / "F0.json").read_text(encoding="utf-8"))
        for row in fixture["products"]:
            image = settings.BASE_DIR / row["image"]
            if not image.is_file() or image.parent != settings.BASE_DIR / "assets":
                raise CommandError(f"Не найдено локальное изображение: {row['image']}")

        if reset:
            Order.objects.all().delete()
            Product.objects.all().delete()
            User.objects.all().delete()
        elif Order.objects.exists() or Product.objects.exists() or User.objects.exists():
            raise CommandError("Данные уже есть. Для явного сброса учебной БД используйте --reset.")

        Session.objects.all().delete()
        for row in fixture["products"]:
            image = Path(row["image"]).as_posix()
            Product.objects.create(sku=row["sku"], name=row["name"], description=row["description"],
                                   image=image, stock=row["stock"], price=Decimal(row["price_rub"]))
        for row in fixture["users"]:
            create = User.objects.create_superuser if row["role"] == "admin" else User.objects.create_user
            create(email=row["email"], password=row["password"])
        self.stdout.write(self.style.SUCCESS("F0 загружен: 4 товара, 2 покупателя, 1 администратор; заказы и корзины пусты."))

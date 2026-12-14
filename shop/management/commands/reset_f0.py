import json
import shutil
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import Order, Product, User


class Command(BaseCommand):
    help = "Удаляет данные магазина и сессии, затем загружает учебный набор F0."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Подтверждение сброса данных магазина.")

    def handle(self, *args, **options):
        if not options["yes"]:
            raise CommandError("Сброс удалит товары, аккаунты, заказы и корзины. Для подтверждения добавьте --yes.")

        manifest = settings.BASE_DIR / "F0.json"
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if data["id"] != "F0" or data["currency"] != "RUB":
                raise ValueError("Ожидается набор F0 в рублях.")
            products = []
            for row in data["products"]:
                relative = Path(row["image"])
                source = manifest.parent / relative
                if relative.parent != Path("assets") or not source.is_file():
                    raise ValueError(f"Изображение F0 не найдено: {relative}")
                product = Product(sku=row["sku"], name=row["name"], description=row["description"],
                                  image=f"f0/{relative.name}", price=Decimal(row["price_rub"]), stock=row["stock"])
                product.full_clean(validate_unique=False, validate_constraints=False)
                products.append((product, source))
        except (OSError, KeyError, ValueError) as exc:
            raise CommandError(f"Не удалось прочитать F0: {exc}") from exc

        with transaction.atomic():
            Order.objects.all().delete()
            Product.objects.all().delete()
            User.objects.all().delete()
            Session.objects.all().delete()
            for row in data["users"]:
                creator = User.objects.create_superuser if row["role"] == "admin" else User.objects.create_user
                creator(email=row["email"], password=row["password"])
            for product, source in products:
                target = settings.MEDIA_ROOT / product.image.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                product.save()
        self.stdout.write(self.style.SUCCESS(f"F0 загружен: {len(products)} товара, {len(data['users'])} аккаунта. Заказов и корзин нет."))

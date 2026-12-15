from django.core.management.base import BaseCommand
from django.db import transaction

from shop.demo_sellers import prepare_demo_sellers


class Command(BaseCommand):
    help = "Создать недостающих учебных продавцов и их аккаунты без изменения товаров и заказов."

    @transaction.atomic
    def handle(self, *args, **options):
        prepare_demo_sellers(mixed=True, accounts=True)
        self.stdout.write(self.style.SUCCESS("Кабинеты учебных продавцов подготовлены; товары и заказы не изменены."))

from django.core.management.base import BaseCommand

from shop.seller_fixtures import seed_seller_accounts


class Command(BaseCommand):
    help = "Добавляет учебные кабинеты V1 и V2, не меняя прежние ставки, товары или заказы."

    def handle(self, *args, **options):
        seed_seller_accounts()
        self.stdout.write(self.style.SUCCESS("Учебные кабинеты V1 и V2 подготовлены."))

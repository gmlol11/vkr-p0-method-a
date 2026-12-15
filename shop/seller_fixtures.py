from decimal import Decimal

from django.core.management.base import CommandError
from django.db import transaction

from .models import Seller, User


@transaction.atomic
def seed_seller_accounts():
    sellers = {}
    for code, name, rate, email, password in (
        ("V1", "Бумага", "10.00", "v1@p3.example.test", "SellerOne!2026"),
        ("V2", "Письмо", "12.50", "v2@p3.example.test", "SellerTwo!2026"),
    ):
        seller, _ = Seller.objects.get_or_create(code=code, defaults={"name": name, "rate": Decimal(rate)})
        seller = Seller.objects.select_for_update().get(pk=seller.pk)
        if seller.account_id is None:
            if User.objects.filter(email=email).exists():
                raise CommandError(f"Email {email} занят. Существующий аккаунт не изменён.")
            seller.account = User.objects.create_user(email=email, password=password)
            seller.save(update_fields=["account"])
        sellers[code] = seller
    return sellers

from decimal import Decimal

from django.core.management.base import CommandError

from .models import Seller, User


DEMO_SELLERS = (
    ("V1", "Бумага", "10.00", "v1@p3.example.test", "SellerOne!2026"),
    ("V2", "Письмо", "12.50", "v2@p3.example.test", "SellerTwo!2026"),
)


def prepare_demo_sellers(*, mixed, accounts):
    for code, name, rate, email, password in DEMO_SELLERS if mixed else DEMO_SELLERS[:1]:
        seller, _ = Seller.objects.get_or_create(code=code, defaults={"name": name, "commission_rate": Decimal(rate)})
        if accounts and not seller.account_id:
            if User.objects.filter(email__iexact=email).exists():
                raise CommandError(f"Адрес {email} уже занят. Существующий аккаунт не назначен продавцом.")
            seller.account = User.objects.create_user(email=email, password=password)
            seller.save(update_fields=["account"])

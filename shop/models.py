import uuid
from decimal import Decimal

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, username):
        return self.get(email=username.strip().lower())

    async def aget_by_natural_key(self, username):
        return await self.aget(email=username.strip().lower())

    def create_user(self, email, password=None, **extra_fields):
        if not email or not email.strip():
            raise ValueError("Email обязателен.")
        user = self.model(email=email.strip().lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField("Email", unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()


class Product(models.Model):
    sku = models.CharField("Код товара", max_length=48, unique=True, validators=[
        RegexValidator(r"\A[A-Za-z0-9_-]+\Z", "Используйте латинские буквы, цифры, дефис или подчёркивание."),
    ])
    name = models.CharField("Название", max_length=200)
    description = models.TextField("Описание")
    image = models.ImageField("Изображение", upload_to="products/")
    price = models.DecimalField("Цена, ₽", max_digits=12, decimal_places=2, validators=[
        MinValueValidator(Decimal("0.01")),
    ])
    stock = models.PositiveIntegerField("Остаток")

    class Meta:
        ordering = ("sku",)
        verbose_name = "товар"
        verbose_name_plural = "товары"
        constraints = [models.CheckConstraint(condition=Q(price__gt=0), name="shop_price_positive")]

    def __str__(self):
        return f"{self.sku} · {self.name}"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending_payment", "Ожидает оплаты"
        PAID = "paid", "Оплачен"
        FAILED = "payment_failed", "Ошибка оплаты"

    class Failure(models.TextChoices):
        DECLINED = "provider_decline", "Учебный провайдер отклонил оплату"
        STOCK = "insufficient_stock", "Недостаточно товара на складе"

    number = models.UUIDField("Номер", default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Покупатель")
    recipient = models.CharField("Получатель", max_length=100)
    phone = models.CharField("Телефон", max_length=16)
    address = models.CharField("Адрес", max_length=500)
    total = models.DecimalField("Итог, ₽", max_digits=24, decimal_places=2)
    paid_amount = models.DecimalField("Подтверждённая оплата, ₽", max_digits=24, decimal_places=2, default=0)
    status = models.CharField("Состояние", max_length=20, choices=Status.choices, default=Status.PENDING)
    failure = models.CharField("Причина отказа", max_length=24, choices=Failure.choices, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "заказ"
        verbose_name_plural = "заказы"

    def __str__(self):
        return str(self.number)


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    sku = models.CharField("Код товара", max_length=48)
    name = models.CharField("Название", max_length=200)
    quantity = models.PositiveIntegerField("Количество")
    unit_price = models.DecimalField("Цена за шт., ₽", max_digits=12, decimal_places=2)

    class Meta:
        ordering = ("pk",)
        verbose_name = "позиция"
        verbose_name_plural = "позиции"
        constraints = [
            models.UniqueConstraint(fields=("order", "product"), name="shop_one_line_per_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="shop_line_quantity_positive"),
        ]

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    def __str__(self):
        return self.name

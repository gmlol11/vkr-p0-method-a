from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.templatetags.static import static


def normalize_email(email):
    return email.strip().lower()


class UserManager(DjangoUserManager):
    def get_by_natural_key(self, username):
        return self.get(email=normalize_email(username))

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Требуется email")
        user = self.model(email=normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Администратор должен иметь права персонала и суперпользователя")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField("email", unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()


def product_upload(instance, filename):
    return f"products/{uuid4().hex}{Path(filename).suffix.lower()}"


class Product(models.Model):
    sku = models.CharField("код товара", max_length=64, unique=True, validators=[
        RegexValidator(r"\A[-a-zA-Z0-9_]+\Z", "Используйте латинские буквы, цифры, дефис или подчёркивание."),
    ])
    name = models.CharField("название", max_length=200)
    description = models.TextField("описание")
    image = models.ImageField("изображение", upload_to=product_upload)
    price = models.DecimalField("цена, ₽", max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    stock = models.PositiveIntegerField("остаток")

    @property
    def image_url(self):
        if self.image.name.startswith("assets/"):
            return static("fixture/" + self.image.name.removeprefix("assets/"))
        return self.image.url

    def __str__(self):
        return self.name

    class Meta:
        ordering = ["sku"]
        verbose_name = "товар"
        verbose_name_plural = "товары"
        constraints = [models.CheckConstraint(check=models.Q(price__gt=0), name="product_price_positive")]


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending_payment", "Ожидает оплаты"
        PAID = "paid", "Оплачен"
        FAILED = "payment_failed", "Ошибка оплаты"

    class Failure(models.TextChoices):
        DECLINE = "provider_decline", "Учебный провайдер отклонил оплату"
        STOCK = "insufficient_stock", "Недостаточно товара на складе"

    number = models.UUIDField("номер", default=uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="покупатель")
    recipient = models.CharField("получатель", max_length=100)
    phone = models.CharField("телефон", max_length=16)
    address = models.CharField("адрес", max_length=500)
    total = models.DecimalField("сумма заказа, ₽", max_digits=30, decimal_places=2)
    paid_amount = models.DecimalField("подтверждённая сумма, ₽", max_digits=30, decimal_places=2, default=0)
    status = models.CharField("состояние", choices=Status.choices, default=Status.PENDING, max_length=16)
    failure_reason = models.CharField("причина отказа", choices=Failure.choices, max_length=20, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    def __str__(self):
        return str(self.number)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "заказ"
        verbose_name_plural = "заказы"


class OrderLine(models.Model):
    order = models.ForeignKey(Order, related_name="lines", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    sku = models.CharField("код товара", max_length=64)
    name = models.CharField("название", max_length=200)
    quantity = models.PositiveIntegerField("количество")
    price = models.DecimalField("цена за единицу, ₽", max_digits=12, decimal_places=2)

    @property
    def subtotal(self):
        return self.price * self.quantity

    class Meta:
        ordering = ["pk"]
        verbose_name = "позиция"
        verbose_name_plural = "позиции заказа"
        constraints = [
            models.UniqueConstraint(fields=["order", "product"], name="order_one_line_per_product"),
            models.CheckConstraint(check=models.Q(quantity__gt=0), name="order_line_quantity_positive"),
        ]

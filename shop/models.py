import uuid
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from functools import cached_property

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower


ZERO = Decimal("0.00")
MAX_COMMISSION_CAP = Decimal("999999.99")


def normalize_email(email):
    return email.strip().lower()


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **fields):
        if not email or not normalize_email(email):
            raise ValueError("Email обязателен.")
        user = self.model(email=normalize_email(email), **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **fields):
        fields.setdefault("is_staff", True)
        fields.setdefault("is_superuser", True)
        if not fields["is_staff"] or not fields["is_superuser"]:
            raise ValueError("Администратору нужны оба признака: is_staff и is_superuser.")
        return self.create_user(email, password, **fields)

    def get_by_natural_key(self, email):
        return super().get_by_natural_key(normalize_email(email))


class User(AbstractUser):
    username = None
    email = models.EmailField("email", unique=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="user_email_case_unique")]


class Seller(models.Model):
    code = models.CharField("Код продавца", max_length=20, primary_key=True)
    name = models.CharField("Название", max_length=200)
    account = models.OneToOneField(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="seller_profile", verbose_name="Аккаунт")
    commission_rate = models.DecimalField("Комиссия, %", max_digits=5, decimal_places=2,
                                          validators=[MinValueValidator(ZERO), MaxValueValidator(Decimal("100.00"))])
    commission_cap = models.DecimalField("Предел комиссии, ₽", max_digits=8, decimal_places=2, null=True, blank=True,
                                         validators=[MinValueValidator(ZERO), MaxValueValidator(MAX_COMMISSION_CAP)],
                                         help_text="От 0,00 до 999 999,99 ₽. Пустое поле — без предела.")

    class Meta:
        ordering = ["code"]
        verbose_name = "продавец"
        verbose_name_plural = "продавцы"
        constraints = [
            models.CheckConstraint(condition=models.Q(commission_rate__gte=0, commission_rate__lte=100),
                                   name="seller_commission_rate_bounds"),
            models.CheckConstraint(condition=models.Q(commission_cap__isnull=True) |
                                   models.Q(commission_cap__gte=0, commission_cap__lte=MAX_COMMISSION_CAP),
                                   name="seller_commission_cap_bounds"),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Product(models.Model):
    sku = models.CharField("Код товара", max_length=48, unique=True)
    name = models.CharField("Название", max_length=200)
    description = models.TextField("Описание")
    image = models.ImageField("Изображение", upload_to="products/")
    price = models.DecimalField("Цена, ₽", max_digits=12, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])
    stock = models.PositiveBigIntegerField("Физическое наличие W1")
    reserved = models.PositiveBigIntegerField("Резерв W1", default=0, editable=False)
    stock_w2 = models.PositiveBigIntegerField("Физическое наличие W2", default=0)
    reserved_w2 = models.PositiveBigIntegerField("Резерв W2", default=0, editable=False)
    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, default="V1", verbose_name="Продавец")

    class Meta:
        ordering = ["sku"]
        verbose_name = "товар"
        verbose_name_plural = "товары"
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gt=0), name="product_positive_price"),
            models.CheckConstraint(condition=models.Q(stock__gte=models.F("reserved")), name="product_reserve_within_stock"),
            models.CheckConstraint(condition=models.Q(stock_w2__gte=models.F("reserved_w2")), name="product_reserve_w2_within_stock"),
        ]

    @property
    def available_w1(self):
        return self.stock - self.reserved

    @property
    def available_w2(self):
        return self.stock_w2 - self.reserved_w2

    @property
    def available(self):
        return self.available_w1 + self.available_w2

    def __str__(self):
        return f"{self.sku} · {self.name}"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending_payment", "Ожидает оплаты"
        PROCESSING = "payment_processing", "Ожидает подтверждения оплаты"
        PAID = "paid", "Оплачен"
        FAILED = "payment_failed", "Ошибка оплаты"
        CANCELLED = "cancelled", "Отменён"

    class Failure(models.TextChoices):
        DECLINED = "provider_decline", "Имитатор отклонил платёж"
        STOCK = "insufficient_stock", "Недостаточно товара на складе"

    class Cancellation(models.TextChoices):
        BUYER = "buyer", "Отменил покупатель"
        STAFF = "staff", "Отменил сотрудник"
        MIGRATION = "migration_stock", "Не хватило товара при переходе"

    number = models.UUIDField("Номер", default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Покупатель")
    recipient = models.CharField("Имя получателя", max_length=100)
    phone = models.CharField("Телефон", max_length=16)
    address = models.CharField("Адрес", max_length=500)
    total = models.DecimalField("Сумма заказа, ₽", max_digits=30, decimal_places=2)
    paid_amount = models.DecimalField("Подтверждённая сумма, ₽", max_digits=30, decimal_places=2, default=ZERO)
    status = models.CharField("Состояние", choices=Status.choices, max_length=20, default=Status.PENDING)
    failure = models.CharField("Причина отказа", choices=Failure.choices, max_length=20, blank=True)
    cancellation = models.CharField("Причина отмены", choices=Cancellation.choices, max_length=20, blank=True)
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "заказ"
        verbose_name_plural = "заказы"

    def __str__(self):
        return str(self.number)

    @property
    def refund_amount(self):
        return sum((item.unit_price * item.returned for item in self.items.all()), ZERO)

    @property
    def net_paid(self):
        return self.paid_amount - self.refund_amount

    @property
    def fulfillment(self):
        items = list(self.items.all())
        if not any(item.shipped for item in items):
            return "Не отгружен"
        if all(item.shipped == item.quantity for item in items):
            return "Отгружен"
        return "Частично отгружен"


@dataclass(frozen=True)
class Settlement:
    paid: Decimal
    refunded: Decimal
    base: Decimal
    commission: Decimal
    payout: Decimal

    @classmethod
    def calculate(cls, paid, refunded, rate, cap=None):
        base = paid - refunded
        commission = (base * rate / Decimal(100)).quantize(ZERO, rounding=ROUND_HALF_UP)
        if cap is not None:
            commission = min(commission, cap)
        return cls(paid, refunded, base, commission, base - commission)


class OrderPart(models.Model):
    number = models.UUIDField("Номер части", default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="parts")
    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, related_name="parts", verbose_name="Продавец")
    seller_name = models.CharField("Сохранённое название продавца", max_length=200)
    commission_rate = models.DecimalField("Сохранённая комиссия, %", max_digits=5, decimal_places=2)
    commission_cap = models.DecimalField("Сохранённый предел комиссии, ₽", max_digits=8, decimal_places=2,
                                         null=True, blank=True, editable=False)

    class Meta:
        ordering = ["seller_id", "pk"]
        verbose_name = "часть заказа"
        verbose_name_plural = "части заказов"
        constraints = [
            models.UniqueConstraint(fields=["order", "seller"], name="order_single_part_per_seller"),
            models.CheckConstraint(condition=models.Q(commission_cap__isnull=True) |
                                   models.Q(commission_cap__gte=0, commission_cap__lte=MAX_COMMISSION_CAP),
                                   name="order_part_commission_cap_bounds"),
        ]

    @cached_property
    def settlement(self):
        if self.order.status != Order.Status.PAID:
            return Settlement.calculate(ZERO, ZERO, self.commission_rate, self.commission_cap)
        items = list(self.items.all())
        paid = sum((item.subtotal for item in items), ZERO)
        refunded = sum((item.unit_price * item.returned for item in items), ZERO)
        return Settlement.calculate(paid, refunded, self.commission_rate, self.commission_cap)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    part = models.ForeignKey(OrderPart, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, verbose_name="Товар каталога")
    sku = models.CharField("Код товара", max_length=48)
    name = models.CharField("Название", max_length=200)
    unit_price = models.DecimalField("Цена за единицу, ₽", max_digits=12, decimal_places=2)
    quantity = models.PositiveIntegerField("Количество")
    shipped = models.PositiveIntegerField("Отгружено", default=0, editable=False)
    returned = models.PositiveIntegerField("Возвращено", default=0, editable=False)
    quantity_w2 = models.PositiveIntegerField("Выделено W2", default=0, editable=False)
    shipped_w2 = models.PositiveIntegerField("Отгружено W2", default=0, editable=False)
    returned_w2 = models.PositiveIntegerField("Возвращено W2", default=0, editable=False)

    class Meta:
        ordering = ["pk"]
        verbose_name = "позиция"
        verbose_name_plural = "позиции"
        constraints = [
            models.UniqueConstraint(fields=["order", "product"], name="order_single_product_line"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="order_item_positive_quantity"),
            models.CheckConstraint(condition=models.Q(shipped__lte=models.F("quantity")), name="order_item_shipped_within_quantity"),
            models.CheckConstraint(condition=models.Q(returned__lte=models.F("shipped")), name="order_item_returned_within_shipped"),
            models.CheckConstraint(condition=models.Q(quantity_w2__lte=models.F("quantity")), name="order_item_w2_quantity_bound"),
            models.CheckConstraint(condition=models.Q(quantity_w2__gte=models.F("shipped_w2"), shipped__gte=models.F("shipped_w2")), name="order_item_w2_shipped_bound"),
            models.CheckConstraint(condition=models.Q(shipped_w2__gte=models.F("returned_w2"), returned__gte=models.F("returned_w2")), name="order_item_w2_returned_bound"),
            models.CheckConstraint(condition=models.Q(shipped__lte=models.F("quantity") - models.F("quantity_w2") + models.F("shipped_w2")), name="order_item_w1_shipped_bound"),
            models.CheckConstraint(condition=models.Q(returned__lte=models.F("shipped") - models.F("shipped_w2") + models.F("returned_w2")), name="order_item_w1_returned_bound"),
        ]

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    @property
    def quantity_w1(self):
        return self.quantity - self.quantity_w2

    @property
    def shipped_w1(self):
        return self.shipped - self.shipped_w2

    @property
    def returned_w1(self):
        return self.returned - self.returned_w2

    @property
    def can_ship(self):
        return self.shipped < self.quantity

    @property
    def can_return(self):
        return self.returned < self.shipped

    def __str__(self):
        return self.name


class PaymentEvent(models.Model):
    class Outcome(models.TextChoices):
        SUCCESS = "success", "Успех"
        DECLINE = "decline", "Отказ"

    identifier = models.CharField(max_length=100, primary_key=True)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payment_events")
    outcome = models.CharField(max_length=7, choices=Outcome.choices)
    applied = models.BooleanField()
    queued = models.BooleanField(default=False, db_index=True)


class PaymentQueueControl(models.Model):
    paused = models.BooleanField(default=False)

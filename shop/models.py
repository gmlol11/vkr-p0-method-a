import uuid
from decimal import Decimal

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils.functional import cached_property

from .settlement import settle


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

    @property
    def is_seller(self):
        return hasattr(self, "seller_profile")


class Seller(models.Model):
    code = models.CharField("Код", max_length=32, unique=True)
    name = models.CharField("Название", max_length=200)
    rate = models.DecimalField("Ставка комиссии, %", max_digits=5, decimal_places=2, validators=[
        MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100")),
    ])
    account = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="seller_profile")

    class Meta:
        ordering = ("code",)
        verbose_name = "продавец"
        verbose_name_plural = "продавцы"
        constraints = [models.CheckConstraint(condition=Q(rate__gte=0, rate__lte=100), name="shop_seller_rate_range")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Product(models.Model):
    seller = models.ForeignKey(Seller, on_delete=models.PROTECT, verbose_name="Продавец")
    sku = models.CharField("Код товара", max_length=48, unique=True, validators=[
        RegexValidator(r"\A[A-Za-z0-9_-]+\Z", "Используйте латинские буквы, цифры, дефис или подчёркивание."),
    ])
    name = models.CharField("Название", max_length=200)
    description = models.TextField("Описание")
    image = models.ImageField("Изображение", upload_to="products/")
    price = models.DecimalField("Цена, ₽", max_digits=12, decimal_places=2, validators=[
        MinValueValidator(Decimal("0.01")),
    ])
    stock = models.PositiveBigIntegerField("W1 · Физическое наличие")
    reserved = models.PositiveBigIntegerField("W1 · Резерв", default=0, editable=False)
    stock_w2 = models.PositiveBigIntegerField("W2 · Физическое наличие", default=0)
    reserved_w2 = models.PositiveBigIntegerField("W2 · Резерв", default=0, editable=False)

    class Meta:
        ordering = ("sku",)
        verbose_name = "товар"
        verbose_name_plural = "товары"
        constraints = [
            models.CheckConstraint(condition=Q(price__gt=0), name="shop_price_positive"),
            models.CheckConstraint(condition=Q(stock__gte=F("reserved")), name="shop_stock_covers_reserve"),
            models.CheckConstraint(condition=Q(stock_w2__gte=F("reserved_w2")), name="shop_w2_stock_covers_reserve"),
        ]

    @property
    def available_stock(self):
        return self.available_w1 + self.available_w2

    @property
    def available_w1(self):
        return self.stock - self.reserved

    @property
    def available_w2(self):
        return self.stock_w2 - self.reserved_w2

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
        DECLINED = "provider_decline", "Учебный провайдер отклонил оплату"
        STOCK = "insufficient_stock", "Недостаточно товара на складе"

    class Cancellation(models.TextChoices):
        REQUESTED = "requested", "Отмена покупателем или сотрудником"
        MIGRATION_STOCK = "migration_stock", "Не хватило товара при переходе"

    number = models.UUIDField("Номер", default=uuid.uuid4, unique=True, editable=False)
    buyer = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="Покупатель")
    recipient = models.CharField("Получатель", max_length=100)
    phone = models.CharField("Телефон", max_length=16)
    address = models.CharField("Адрес", max_length=500)
    total = models.DecimalField("Итог, ₽", max_digits=24, decimal_places=2)
    paid_amount = models.DecimalField("Подтверждённая оплата, ₽", max_digits=24, decimal_places=2, default=0)
    status = models.CharField("Состояние", max_length=20, choices=Status.choices, default=Status.PENDING)
    failure = models.CharField("Причина отказа", max_length=24, choices=Failure.choices, blank=True)
    cancellation = models.CharField("Причина отмены", max_length=24, choices=Cancellation.choices, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        verbose_name = "заказ"
        verbose_name_plural = "заказы"

    def __str__(self):
        return str(self.number)

    @property
    def fulfillment(self):
        lines = list(self.lines.all())
        if not any(line.shipped for line in lines):
            return "Не отгружен"
        return "Отгружен" if all(line.shipped == line.quantity for line in lines) else "Частично отгружен"

    @property
    def shipped_quantity(self):
        return sum(line.shipped for line in self.lines.all())

    @property
    def refund_total(self):
        return sum((line.unit_price * line.returned for line in self.lines.all()), Decimal("0.00"))

    @property
    def net_paid(self):
        return self.paid_amount - self.refund_total


class OrderPart(models.Model):
    number = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="parts")
    seller = models.ForeignKey(Seller, on_delete=models.PROTECT)
    seller_code = models.CharField(max_length=32)
    seller_name = models.CharField(max_length=200)
    rate = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ("seller_code", "pk")
        constraints = [models.UniqueConstraint(fields=("order", "seller"), name="shop_one_part_per_seller")]

    @cached_property
    def subtotal(self):
        return sum((line.subtotal for line in self.lines.all()), Decimal("0.00"))

    @cached_property
    def settlement(self):
        if self.order.status != Order.Status.PAID:
            return settle(Decimal("0.00"), Decimal("0.00"), self.rate)
        refunds = sum((line.unit_price * line.returned for line in self.lines.all()), Decimal("0.00"))
        return settle(self.subtotal, refunds, self.rate)


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    part = models.ForeignKey(OrderPart, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    sku = models.CharField("Код товара", max_length=48)
    name = models.CharField("Название", max_length=200)
    quantity = models.PositiveIntegerField("Количество")
    unit_price = models.DecimalField("Цена за шт., ₽", max_digits=12, decimal_places=2)
    shipped = models.PositiveIntegerField("Отгружено", default=0)
    returned = models.PositiveIntegerField("Возвращено", default=0)
    allocated_w2 = models.PositiveIntegerField("Распределено на W2", default=0, editable=False)

    class Meta:
        ordering = ("pk",)
        verbose_name = "позиция"
        verbose_name_plural = "позиции"
        constraints = [
            models.UniqueConstraint(fields=("order", "product"), name="shop_one_line_per_product"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="shop_line_quantity_positive"),
            models.CheckConstraint(condition=Q(quantity__gte=F("shipped")), name="shop_line_shipped_limit"),
            models.CheckConstraint(condition=Q(shipped__gte=F("returned")), name="shop_line_returned_limit"),
            models.CheckConstraint(condition=Q(quantity__gte=F("allocated_w2")), name="shop_line_w2_limit"),
        ]

    @property
    def subtotal(self):
        return self.unit_price * self.quantity

    @property
    def allocated_w1(self):
        return self.quantity - self.allocated_w2

    @property
    def shipped_w1(self):
        return min(self.shipped, self.allocated_w1)

    @property
    def shipped_w2(self):
        return self.shipped - self.shipped_w1

    @property
    def returned_w1(self):
        return min(self.returned, self.shipped_w1)

    @property
    def returned_w2(self):
        return self.returned - self.returned_w1

    def __str__(self):
        return self.name


class PaymentEvent(models.Model):
    class Outcome(models.TextChoices):
        SUCCESS = "success", "Успех"
        DECLINE = "decline", "Отказ"

    event_id = models.UUIDField(primary_key=True, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="payment_events")
    outcome = models.CharField(max_length=7, choices=Outcome.choices)
    queued = models.BooleanField(default=False, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("order",), condition=Q(queued=True),
                                               name="shop_one_queued_payment_per_order")]

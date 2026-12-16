import re

from django import forms
from django.contrib import admin
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.urls import reverse
from django.utils.html import format_html

from .forms import WholeNumberField
from .models import Order, OrderItem, Product, Seller


admin.site.site_header = "Штрих · управление магазином"
admin.site.site_title = "Штрих · администрирование"
admin.site.index_title = "Управление магазином"


class ProductForm(forms.ModelForm):
    stock = WholeNumberField(label="Физическое наличие W1", min_value=0, max_value=2147483647)
    stock_w2 = WholeNumberField(label="Физическое наличие W2", min_value=0, max_value=2147483647, initial=0)
    image = forms.ImageField(label="Изображение", validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp", "gif"])])

    class Meta:
        model = Product
        fields = "__all__"

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image != self.instance.image and image.image.format not in {"PNG", "JPEG", "WEBP", "GIF"}:
            raise forms.ValidationError("Загрузите PNG, JPEG, WebP или GIF.")
        return image

    def clean_stock(self):
        stock = self.cleaned_data["stock"]
        if stock < self.instance.reserved:
            raise forms.ValidationError(f"Физическое наличие W1 не может быть меньше резерва ({self.instance.reserved} шт.).")
        return stock

    def clean_stock_w2(self):
        stock = self.cleaned_data["stock_w2"]
        if stock < self.instance.reserved_w2:
            raise forms.ValidationError(f"Физическое наличие W2 не может быть меньше резерва ({self.instance.reserved_w2} шт.).")
        return stock


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    list_display = ("sku", "name", "seller", "price", "stock", "reserved", "available_w1", "stock_w2", "reserved_w2", "available_w2")
    list_select_related = ("seller",)
    search_fields = ("sku", "name")
    actions = None
    warehouse_fields = ("reserved", "available_w1", "reserved_w2", "available_w2")
    fields = ("sku", "name", "description", "image", "price", "seller", ("stock", "reserved", "available_w1"),
              ("stock_w2", "reserved_w2", "available_w2"))

    def get_readonly_fields(self, request, obj=None):
        return ("sku", *self.warehouse_fields) if obj else self.warehouse_fields

    @admin.display(description="Доступно W1")
    def available_w1(self, obj):
        return obj.available_w1 if obj.stock is not None else "—"

    @admin.display(description="Доступно W2")
    def available_w2(self, obj):
        return obj.available_w2 if obj.stock_w2 is not None else "—"

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST" and object_id and object_id.isascii() and object_id.isdigit() and len(object_id) <= 19:
            with transaction.atomic():
                list(Product.objects.select_for_update().filter(pk=object_id).values_list("pk", flat=True))
                return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)


class CommissionCapField(forms.DecimalField):
    widget = forms.TextInput(attrs={"inputmode": "decimal"})

    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip()
            if value and not re.fullmatch(
                r"(?:[0-9]+|[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+)(?:[.,][0-9]{1,2})?", value
            ):
                raise forms.ValidationError("Введите сумму с точностью до копейки.", code="invalid")
            value = re.sub(r"[ \u00a0\u202f]", "", value).replace(",", ".")
        return super().to_python(value)


class SellerForm(forms.ModelForm):
    class Meta:
        model = Seller
        fields = ("name", "commission_rate", "commission_cap")
        field_classes = {"commission_cap": CommissionCapField}


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    form = SellerForm
    list_display = ("code", "name", "commission_rate", "commission_cap", "account")
    fields = list_display
    readonly_fields = ("code", "account")
    actions = None

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ItemsInline(admin.TabularInline):
    model = OrderItem
    fields = ("sku", "name", "unit_price", "quantity", "shipped", "returned", "warehouse_split", "line_total")
    readonly_fields = fields
    extra = 0
    can_delete = False

    @admin.display(description="Стоимость позиции, ₽")
    def line_total(self, obj):
        return obj.subtotal

    @admin.display(description="Выделено / отгружено / возвращено")
    def warehouse_split(self, item):
        return format_html("W1: {} / {} / {}<br>W2: {} / {} / {}", item.quantity_w1, item.shipped_w1,
                           item.returned_w1, item.quantity_w2, item.shipped_w2, item.returned_w2)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("shop.view_order")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "buyer", "created_at", "status", "total", "paid_amount")
    list_select_related = ("buyer",)
    list_filter = ("status",)
    search_fields = ("number__iexact", "buyer__email")
    fields = ("workspace", "number", "buyer", "created_at", "status", "failure", "cancellation", "fulfillment",
              "total", "paid_amount", "refund_total", "net_total", "recipient", "phone", "address")
    readonly_fields = fields
    inlines = (ItemsInline,)
    actions = None

    @admin.display(description="Действия сотрудника")
    def workspace(self, obj):
        return format_html('<a href="{}">Открыть действия по заказу</a>', reverse("order", kwargs={"number": obj.number}))

    @admin.display(description="Исполнение")
    def fulfillment(self, obj):
        return obj.fulfillment

    @admin.display(description="Возвращено, ₽")
    def refund_total(self, obj):
        return obj.refund_amount

    @admin.display(description="После возвратов, ₽")
    def net_total(self, obj):
        return obj.net_paid

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

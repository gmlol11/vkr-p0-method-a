from django import forms
from django.contrib import admin
from django.core.validators import FileExtensionValidator
from django.db import transaction

from .forms import WholeNumberField
from .models import Order, OrderItem, Product


admin.site.site_header = "Штрих · управление магазином"
admin.site.site_title = "Штрих · администрирование"
admin.site.index_title = "Управление магазином"


class ProductForm(forms.ModelForm):
    stock = WholeNumberField(label="Остаток", min_value=0, max_value=2147483647)
    image = forms.ImageField(label="Изображение", validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp", "gif"])])

    class Meta:
        model = Product
        fields = "__all__"

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image != self.instance.image and image.image.format not in {"PNG", "JPEG", "WEBP", "GIF"}:
            raise forms.ValidationError("Загрузите PNG, JPEG, WebP или GIF.")
        return image


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    list_display = ("sku", "name", "price", "stock")
    search_fields = ("sku", "name")
    actions = None
    fields = ("sku", "name", "description", "image", "price", "stock")

    def get_readonly_fields(self, request, obj=None):
        return ("sku",) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST" and object_id and object_id.isascii() and object_id.isdigit() and len(object_id) <= 19:
            with transaction.atomic():
                list(Product.objects.select_for_update().filter(pk=object_id).values_list("pk", flat=True))
                return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)


class ItemsInline(admin.TabularInline):
    model = OrderItem
    fields = ("sku", "name", "unit_price", "quantity", "line_total")
    readonly_fields = fields
    extra = 0
    can_delete = False

    @admin.display(description="Стоимость позиции, ₽")
    def line_total(self, obj):
        return obj.subtotal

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
    fields = ("number", "buyer", "created_at", "status", "failure", "total", "paid_amount", "recipient", "phone", "address")
    readonly_fields = fields
    inlines = (ItemsInline,)
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

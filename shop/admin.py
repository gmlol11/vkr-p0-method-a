from django import forms
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .forms import WholeNumberField
from .models import Order, OrderLine, Product


admin.site.site_header = "Поля · Управление магазином"
admin.site.site_title = "Поля"
admin.site.index_title = "Каталог и заказы"


class ProductForm(forms.ModelForm):
    stock = WholeNumberField(label="Остаток", min_value=0, max_value=2147483647)
    image = forms.ImageField(label="Изображение", widget=forms.FileInput(attrs={"accept": "image/*"}))

    class Meta:
        model = Product
        fields = "__all__"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    list_display = ("sku", "name", "price", "stock")
    search_fields = ("sku", "name")

    def get_readonly_fields(self, request, obj=None):
        return ("sku", "current_image") if obj else ()

    @admin.display(description="Текущее изображение")
    def current_image(self, obj):
        return format_html('<img src="{}" alt="{}" width="96" height="96">', obj.image_url, obj.name)

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    fields = readonly_fields = ("sku", "name", "quantity", "price", "line_total")
    extra = 0
    can_delete = False

    @admin.display(description="Стоимость, ₽")
    def line_total(self, obj):
        return obj.subtotal

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "buyer", "status", "total", "paid_amount", "created_at")
    list_filter = ("status",)
    search_fields = ("number", "buyer__email")
    list_select_related = ("buyer",)
    fields = readonly_fields = ("number", "buyer", "status", "failure_reason", "total", "paid_amount",
                                "recipient", "phone", "address", "created_at", "receipt_link")
    inlines = (OrderLineInline,)

    @admin.display(description="Заказ в магазине")
    def receipt_link(self, obj):
        return format_html('<a href="{}">Открыть заказ</a>', reverse("order", args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

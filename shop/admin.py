from django.contrib import admin
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils.html import format_html

from .forms import EmailLoginForm, ProductAdminForm
from .models import Order, OrderLine, Product

admin.site.unregister(Group)
admin.site.site_header = "Линия · Управление магазином"
admin.site.site_title = "Линия · Администрирование"
admin.site.index_title = "Товары и заказы"


class AdminLoginForm(EmailLoginForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise self.get_invalid_login_error()


admin.site.login_form = AdminLoginForm


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    list_display = ("sku", "name", "price", "stock")
    search_fields = ("sku", "name")
    fields = ("sku", "name", "description", "image", "price", "stock")

    def get_readonly_fields(self, request, obj=None):
        return ("sku",) if obj else ()

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    fields = readonly_fields = ("sku", "name", "quantity", "unit_price", "line_total")
    extra = 0
    can_delete = False

    @admin.display(description="Сумма, ₽")
    def line_total(self, obj):
        return obj.subtotal

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "created_at", "buyer", "status", "total", "paid_amount")
    list_filter = ("status",)
    search_fields = ("number__exact", "buyer__email", "recipient")
    list_select_related = ("buyer",)
    fields = readonly_fields = (
        "number", "created_at", "buyer", "recipient", "phone", "address", "status",
        "failure", "total", "paid_amount", "storefront_link",
    )
    inlines = (OrderLineInline,)
    actions = None

    @admin.display(description="Карточка в магазине")
    def storefront_link(self, obj):
        return format_html('<a href="{}">Открыть заказ</a>', reverse("order", args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

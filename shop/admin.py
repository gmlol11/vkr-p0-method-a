from django.contrib import admin
from django.contrib.auth.models import Group
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.html import format_html

from .forms import EmailLoginForm, ProductAdminForm, SellerAdminForm
from .models import Order, OrderLine, Product, Seller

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


@admin.register(Seller)
class SellerAdmin(admin.ModelAdmin):
    form = SellerAdminForm
    list_display = ("code", "name", "rate", "account")
    fields = ("code", "name", "account", "rate")
    readonly_fields = ("code", "name", "account")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductAdminForm
    list_display = ("sku", "name", "price", "stock", "reserved", "available_w1", "stock_w2", "reserved_w2", "available_w2")
    search_fields = ("sku", "name")
    fields = ("sku", "name", "seller", "description", "image", "price", "stock", "reserved", "available_w1",
              "stock_w2", "reserved_w2", "available_w2")

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        initial.setdefault("seller", Seller.objects.filter(code="V1").values_list("pk", flat=True).first())
        return initial

    @admin.display(description="W1 · Доступно")
    def available_w1(self, obj):
        return obj.available_w1 if obj else 0

    @admin.display(description="W2 · Доступно")
    def available_w2(self, obj):
        return obj.available_w2 if obj else 0

    def get_readonly_fields(self, request, obj=None):
        warehouse_metrics = ("reserved", "available_w1", "reserved_w2", "available_w2")
        return ("sku", *warehouse_metrics) if obj else warehouse_metrics

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "POST" and object_id is not None and object_id.isdecimal():
            with transaction.atomic():
                get_object_or_404(self.get_queryset(request).select_for_update(), pk=object_id)
                return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def has_delete_permission(self, request, obj=None):
        return False


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    fields = readonly_fields = ("sku", "name", "seller_snapshot", "quantity", "unit_price", "line_total", "shipped", "returned", "allocation")
    extra = 0
    can_delete = False

    @admin.display(description="Сумма, ₽")
    def line_total(self, obj):
        return obj.subtotal

    @admin.display(description="Продавец в заказе")
    def seller_snapshot(self, obj):
        return f"{obj.part.seller_code} · {obj.part.seller_name}"

    @admin.display(description="Распределение W1 / W2")
    def allocation(self, obj):
        return f"{obj.allocated_w1} / {obj.allocated_w2}"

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
        "failure", "cancellation", "total", "paid_amount", "execution", "refund", "net", "storefront_link",
    )
    inlines = (OrderLineInline,)
    actions = None

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("lines")

    @admin.display(description="Исполнение")
    def execution(self, obj):
        return obj.fulfillment

    @admin.display(description="Сумма возвратов, ₽")
    def refund(self, obj):
        return obj.refund_total

    @admin.display(description="После возвратов, ₽")
    def net(self, obj):
        return obj.net_paid

    @admin.display(description="Карточка в магазине")
    def storefront_link(self, obj):
        return format_html('<a href="{}">Открыть заказ и доступные действия</a>', reverse("order", args=[obj.number]))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

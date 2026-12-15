from django.urls import path

from . import views

urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("products/<slug:sku>/", views.product_detail, name="product"),
    path("cart/", views.cart_detail, name="cart"),
    path("cart/<slug:sku>/add/", views.cart_change, {"action": "add"}, name="cart_add"),
    path("cart/<slug:sku>/update/", views.cart_change, {"action": "update"}, name="cart_update"),
    path("cart/<slug:sku>/remove/", views.cart_change, {"action": "remove"}, name="cart_remove"),
    path("account/login/", views.ShopLoginView.as_view(), name="login"),
    path("account/register/", views.register, name="register"),
    path("account/logout/", views.logout, name="logout"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/", views.order_history, name="orders"),
    path("orders/<uuid:number>/", views.order_detail, name="order"),
    path("orders/<uuid:number>/pay/", views.payment, name="pay"),
    path("orders/<uuid:number>/cancel/", views.cancellation, name="cancel"),
    path("orders/<uuid:number>/lines/<int:line_id>/ship/", views.line_action, {"action": "ship"}, name="ship"),
    path("orders/<uuid:number>/lines/<int:line_id>/return/", views.line_action, {"action": "return"}, name="return"),
    path("seller/", views.seller_parts, name="seller_parts"),
    path("seller/parts/<uuid:number>/", views.seller_part, name="seller_part"),
    path("seller/parts/<uuid:number>/lines/<int:line_id>/ship/", views.seller_line_action, {"action": "ship"}, name="seller_ship"),
    path("seller/parts/<uuid:number>/lines/<int:line_id>/return/", views.seller_line_action, {"action": "return"}, name="seller_return"),
]

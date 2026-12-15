from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import views
from .forms import EmailLoginForm


urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("products/<int:pk>/", views.product_detail, name="product"),
    path("cart/", views.cart_detail, name="cart"),
    path("cart/add/<int:pk>/", views.cart_add, name="cart_add"),
    path("cart/update/<int:pk>/", views.cart_update, name="cart_update"),
    path("cart/remove/<int:pk>/", views.cart_remove, name="cart_remove"),
    path("register/", views.register, name="register"),
    path("login/", LoginView.as_view(authentication_form=EmailLoginForm), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/", views.order_history, name="orders"),
    path("orders/<uuid:number>/", views.order_detail, name="order"),
    path("orders/<uuid:number>/pay/", views.payment, name="payment"),
    path("orders/<uuid:number>/payment-status/", views.payment_status, name="payment_status"),
    path("orders/<uuid:number>/notify/", views.payment_notification, name="payment_notification"),
    path("orders/<uuid:number>/cancel/", views.cancellation, name="cancellation"),
    path("orders/<uuid:number>/items/<int:item_pk>/fulfill/", views.fulfillment, name="fulfillment"),
    path("seller/", views.seller_parts, name="seller_parts"),
    path("seller/parts/<uuid:number>/", views.seller_part, name="seller_part"),
    path("seller/parts/<uuid:number>/items/<int:item_pk>/fulfill/", views.seller_fulfillment, name="seller_fulfillment"),
]

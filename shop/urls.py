from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path, reverse_lazy

from . import views
from .forms import LoginForm


urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("products/<slug:sku>/", views.product_detail, name="product"),
    path("cart/", views.cart, name="cart"),
    path("cart/<slug:sku>/<slug:action>/", views.change_cart, name="change_cart"),
    path("login/", LoginView.as_view(template_name="shop/auth.html", authentication_form=LoginForm), name="login"),
    path("register/", views.register, name="register"),
    path("logout/", LogoutView.as_view(next_page=reverse_lazy("catalog")), name="logout"),
    path("checkout/", views.checkout, name="checkout"),
    path("orders/", views.history, name="history"),
    path("orders/<uuid:number>/", views.order_detail, name="order"),
    path("orders/<uuid:number>/pay/", views.payment, name="payment"),
]

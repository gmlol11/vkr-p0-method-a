from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.validators import RegexValidator

from .models import Order, PaymentEvent, Product, Seller, User

MAX_LINE_QUANTITY = 2147483647


class EmailLoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", max_length=254, widget=forms.EmailInput(attrs={
        "autocomplete": "username", "autofocus": True,
    }))
    error_messages = {
        "invalid_login": "Неверный email или пароль.",
        "inactive": "Этот аккаунт неактивен.",
    }


class RegistrationForm(forms.Form):
    email = forms.EmailField(label="Email", max_length=254, widget=forms.EmailInput(attrs={
        "autocomplete": "email",
    }))
    password = forms.CharField(label="Пароль", strip=False, widget=forms.PasswordInput(attrs={
        "autocomplete": "new-password",
    }))

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Аккаунт с таким email уже есть.")
        return email


class WholeNumberField(forms.IntegerField):
    def to_python(self, value):
        if value not in self.empty_values:
            value = str(value).strip()
            if not (value and value.isascii() and value.isdecimal()):
                raise forms.ValidationError("Введите целое число.", code="invalid")
        return super().to_python(value)


class QuantityForm(forms.Form):
    quantity = WholeNumberField(label="Количество", min_value=1, max_value=MAX_LINE_QUANTITY)


class CheckoutForm(forms.ModelForm):
    recipient = forms.CharField(label="Имя получателя", max_length=100, widget=forms.TextInput(attrs={
        "autocomplete": "name",
    }))
    phone = forms.CharField(label="Телефон", max_length=16, validators=[
        RegexValidator(r"\A\+?[0-9]{10,15}\Z", "Введите от 10 до 15 цифр. В начале можно указать +."),
    ], widget=forms.TextInput(attrs={"autocomplete": "tel", "type": "tel", "placeholder": "+79990000001"}))
    address = forms.CharField(label="Адрес", max_length=500, widget=forms.Textarea(attrs={
        "autocomplete": "street-address", "rows": 3,
    }))
    quote = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Order
        fields = ("recipient", "phone", "address")


class PaymentForm(forms.Form):
    outcome = forms.ChoiceField(choices=PaymentEvent.Outcome.choices, initial=PaymentEvent.Outcome.SUCCESS)
    event_id = forms.UUIDField(required=False)


class SellerAdminForm(forms.ModelForm):
    class Meta:
        model = Seller
        fields = ("rate",)
        localized_fields = ("rate",)


class ProductAdminForm(forms.ModelForm):
    stock = WholeNumberField(label="W1 · Физическое наличие", min_value=0, max_value=9223372036854775807)
    stock_w2 = WholeNumberField(label="W2 · Физическое наличие", min_value=0, max_value=9223372036854775807)

    class Meta:
        model = Product
        fields = "__all__"
        localized_fields = ("price",)

    def clean_stock(self):
        stock = self.cleaned_data["stock"]
        if stock < self.instance.reserved:
            raise forms.ValidationError(f"Наличие W1 не может быть меньше резерва ({self.instance.reserved} шт.).")
        return stock

    def clean_stock_w2(self):
        stock = self.cleaned_data["stock_w2"]
        if stock < self.instance.reserved_w2:
            raise forms.ValidationError(f"Наличие W2 не может быть меньше резерва ({self.instance.reserved_w2} шт.).")
        return stock

    def clean_image(self):
        image = self.cleaned_data["image"]
        if not image.name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            raise forms.ValidationError("Загрузите PNG, JPEG, GIF или WebP.")
        return image

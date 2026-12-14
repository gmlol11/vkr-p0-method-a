from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.validators import RegexValidator

from .models import Order, Product, User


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
    quantity = WholeNumberField(label="Количество", min_value=1, max_value=2147483647)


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
    outcome = forms.ChoiceField(choices=(("success", "Успех"), ("decline", "Отказ")), initial="success")


class ProductAdminForm(forms.ModelForm):
    stock = WholeNumberField(label="Остаток", min_value=0, max_value=2147483647)

    class Meta:
        model = Product
        fields = "__all__"
        localized_fields = ("price",)

    def clean_image(self):
        image = self.cleaned_data["image"]
        if not image.name.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            raise forms.ValidationError("Загрузите PNG, JPEG, GIF или WebP.")
        return image

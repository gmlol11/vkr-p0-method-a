from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.validators import RegexValidator

from .models import User, normalize_email


class LoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))


class RegistrationForm(forms.Form):
    email = forms.EmailField(label="Email", max_length=254,
                            widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(label="Пароль", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Аккаунт с таким email уже существует.")
        return email


class CheckoutForm(forms.Form):
    recipient = forms.CharField(label="Имя получателя", max_length=100,
                                widget=forms.TextInput(attrs={"autocomplete": "shipping name"}))
    phone = forms.CharField(label="Телефон", max_length=16, validators=[
        RegexValidator(r"\A\+?[0-9]{10,15}\Z", "Введите от 10 до 15 цифр, можно с плюсом в начале."),
    ], widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "shipping tel", "placeholder": "+79990000001"}))
    address = forms.CharField(label="Адрес", max_length=500,
                              widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "shipping street-address"}))


class WholeNumberField(forms.IntegerField):
    def to_python(self, value):
        if value not in self.empty_values and not (str(value).isascii() and str(value).isdigit()):
            raise forms.ValidationError("Введите целое число без дробной части.")
        return super().to_python(value)


class QuantityForm(forms.Form):
    quantity = WholeNumberField(min_value=1, max_value=2147483647)


class PaymentForm(forms.Form):
    outcome = forms.ChoiceField(label="Учебный исход", initial="success", choices=[
        ("success", "Успех"), ("decline", "Отказ"),
    ])

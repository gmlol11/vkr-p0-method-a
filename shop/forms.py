import re

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.validators import RegexValidator
from django.db import IntegrityError, transaction

from .models import PaymentEvent, User, normalize_email


class EmailLoginForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email"}))

    def clean_username(self):
        return normalize_email(self.cleaned_data["username"])


class RegistrationForm(forms.Form):
    email = forms.EmailField(label="Email", max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(label="Пароль", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Этот email уже зарегистрирован.")
        return email

    def create_account(self):
        try:
            with transaction.atomic():
                return User.objects.create_user(**self.cleaned_data)
        except IntegrityError:
            self.add_error("email", "Этот email уже зарегистрирован.")
            return None


class WholeNumberField(forms.IntegerField):
    def to_python(self, value):
        if value not in self.empty_values and not re.fullmatch(r"[0-9]{1,20}", str(value).strip()):
            raise forms.ValidationError("Введите целое неотрицательное число.", code="invalid")
        return super().to_python(value)


class CommissionCapField(forms.DecimalField):
    widget = forms.TextInput(attrs={"inputmode": "decimal"})

    def to_python(self, value):
        if value not in self.empty_values:
            value = str(value).strip()
            if value and not re.fullmatch(r"[0-9]+(?:[.,][0-9]{1,2})?", value):
                raise forms.ValidationError("Введите неотрицательную сумму с точностью до копейки.", code="invalid")
            value = value.replace(",", ".")
        return super().to_python(value)


class QuantityForm(forms.Form):
    quantity = WholeNumberField(label="Количество", min_value=1, max_value=2147483647)


class ContactForm(forms.Form):
    recipient = forms.CharField(label="Имя получателя", max_length=100,
                                widget=forms.TextInput(attrs={"autocomplete": "name"}))
    phone = forms.CharField(label="Телефон", max_length=16, validators=[
        RegexValidator(r"\A\+?[0-9]{10,15}\Z", "Введите 10–15 цифр; в начале можно указать +.")
    ], widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+79990000001"}))
    address = forms.CharField(label="Адрес", max_length=500,
                              widget=forms.Textarea(attrs={"rows": 3, "autocomplete": "street-address"}))


class PaymentForm(forms.Form):
    outcome = forms.ChoiceField(label="Исход учебной оплаты", initial=PaymentEvent.Outcome.SUCCESS,
                                choices=PaymentEvent.Outcome.choices)


class NotificationForm(forms.Form):
    identifier = forms.CharField(label="Идентификатор события", max_length=100)
    outcome = forms.ChoiceField(label="Исход уведомления", initial=PaymentEvent.Outcome.SUCCESS,
                                choices=PaymentEvent.Outcome.choices)


class FulfillmentForm(QuantityForm):
    operation = forms.ChoiceField(choices=[("ship", "Отгрузить"), ("return", "Принять возврат")])

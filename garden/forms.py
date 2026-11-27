"""Формы приложения — проверка данных, пришедших от браузера.

Форма в Django выполняет сразу три работы:
  1. рисует HTML-поля в шаблоне ({{ form }} или {{ field }});
  2. проверяет данные (обязательность, длины, форматы, совпадение паролей);
  3. отдаёт view уже очищенные значения в form.cleaned_data.

Поэтому ни один view не занимается разбором request.POST руками —
он просто спрашивает у формы, всё ли в порядке.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from . import constants
from .models import User


class RegisterForm(UserCreationForm):
    """Регистрация: имя, почта и пароль (дважды).

    UserCreationForm уже содержит поля password1/password2 и проверяет,
    что пароли совпадают и проходят валидаторы из settings.py.
    """

    class Meta:
        model = User
        fields = ("display_name", "email")
        labels = {
            "display_name": "Имя",
            "email": "Почта",
        }
        widgets = {
            "display_name": forms.TextInput(
                attrs={"maxlength": constants.MAX_NAME, "autocomplete": "nickname"}
            ),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
        }
        help_texts = {"email": "Почта будет использоваться для входа."}

    def clean_email(self) -> str:
        """Приводит почту к нижнему регистру и проверяет уникальность.

        Django уже проверяет уникальность, но регистр мог «обойти» проверку
        (Ivan@mail.ru и ivan@mail.ru — разные строки). Поэтому сначала
        нормализуем, потом проверяем сами.
        """
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("Игрок с такой почтой уже зарегистрирован.")
        return email

    def clean_display_name(self) -> str:
        """Убирает лишние пробелы и не даёт оставить имя пустым."""
        name = self.cleaned_data["display_name"].strip()
        if not name:
            raise forms.ValidationError("Введите имя.")
        return name[: constants.MAX_NAME]

    def save(self, commit: bool = True) -> User:
        """Сохраняет игрока с нормализованной почтой."""
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.display_name = self.cleaned_data["display_name"]
        if commit:
            user.save()
        return user


class LoginForm(AuthenticationForm):
    """Вход по почте и паролю.

    AuthenticationForm ищет пользователя по USERNAME_FIELD модели, то есть
    по email, но по умолчанию рисует поле с именем «username». Заменяем
    его на поле типа email — тогда браузер подсказывает адрес и проверяет
    формат до отправки.
    """

    username = forms.EmailField(
        label="Почта",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "autofocus": True}
        ),
    )
    password = forms.CharField(
        label="Пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def clean_username(self) -> str:
        """Приводит почту к нижнему регистру перед проверкой пароля.

        Регистрация уже хранит почту в нижнем регистре, но игрок может
        набрать `Ivan@Mail.ru`. Django ищет пользователя точным сравнением,
        поэтому без нормализации такой вход не нашёл бы аккаунт.
        """
        return (self.cleaned_data.get("username") or "").strip().lower()


class DrawForm(forms.Form):
    """Выбор листка омикудзи.

    Номер листка (1–3) нужен только для анимации: какой бы листок игрок
    ни выбрал, исход определяет сервер случайным образом — иначе можно
    было бы «подсмотреть» выгодный вариант в исходниках страницы.
    """

    slip = forms.ChoiceField(
        choices=[(1, "Первый"), (2, "Второй"), (3, "Третий")],
        required=False,
        widget=forms.HiddenInput,
    )
    trial = forms.BooleanField(
        label="Пробный листок", required=False, widget=forms.HiddenInput
    )


class SearchForm(forms.Form):
    """Поиск игрока по имени для отправки конверта."""

    term = forms.CharField(
        label="Имя получателя",
        max_length=constants.MAX_SEARCH_TERM,
        required=False,
        widget=forms.TextInput(
            attrs={
                # id нужен mail.js: скрипт ищет поле по #search-term.
                "id": "search-term",
                "placeholder": "Начните вводить имя",
                "autocomplete": "off",
                "maxlength": constants.MAX_SEARCH_TERM,
            }
        ),
    )


class SendEnvelopeForm(forms.Form):
    """Отправка красного конверта: кому, сколько и с какой запиской.

    request_id — случайный токен, который создаётся при открытии страницы
    и переиспользуется при повторной отправке той же формы. Сервис по нему
    понимает, что операция уже выполнена, и не списывает удачу дважды.
    """

    # Получатель — первичный ключ модели User (целое число), поэтому
    # IntegerField, а не UUIDField: значение подставляет mail.js.
    recipient = forms.IntegerField(widget=forms.HiddenInput)
    amount = forms.IntegerField(
        label="Сколько удачи",
        min_value=1,
        max_value=constants.MAX_AMOUNT,
        widget=forms.NumberInput(attrs={"step": 1, "min": 1}),
    )
    note = forms.CharField(
        label="Записка",
        required=False,
        max_length=constants.MAX_NOTE,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": constants.MAX_NOTE}),
    )
    request_id = forms.UUIDField(
        widget=forms.HiddenInput, initial=uuid.uuid4, required=False
    )

    def clean_note(self) -> str:
        """Обрезает пробелы по краям: пустая записка в базе — это ''."""
        return (self.cleaned_data.get("note") or "").strip()


class TopUpForm(forms.Form):
    """Демо-оплата: пакет монет и «карта» для правдоподобного сценария.

    Настоящих платежей нет: номер карты, срок и CVC проверяются только
    на формат и никуда не сохраняются.
    """

    package = forms.TypedChoiceField(
        label="Пакет монет",
        choices=[(coins, title) for coins, title in constants.COIN_PACKAGES.items()],
        coerce=int,
    )
    card_number = forms.CharField(
        label="Номер карты",
        max_length=19,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "placeholder": "0000 0000 0000 0000",
                "autocomplete": "off",
                "maxlength": 19,
            }
        ),
    )
    expiry = forms.CharField(
        label="Срок действия",
        max_length=5,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "placeholder": "ММ/ГГ",
                "autocomplete": "off",
                "maxlength": 5,
            }
        ),
    )
    cvc = forms.CharField(
        label="CVC",
        max_length=3,
        widget=forms.PasswordInput(
            attrs={
                "inputmode": "numeric",
                "placeholder": "•••",
                "autocomplete": "off",
                "maxlength": 3,
            }
        ),
    )
    request_id = forms.UUIDField(
        widget=forms.HiddenInput, initial=uuid.uuid4, required=False
    )

    def clean_card_number(self) -> str:
        """Оставляет только 16 цифр и проверяет их количество."""
        digits = "".join(ch for ch in self.cleaned_data["card_number"] if ch.isdigit())
        if len(digits) != 16:
            raise forms.ValidationError("Введи 16 цифр номера карты.")
        return digits

    def clean_expiry(self) -> str:
        """Проверяет формат ММ/ГГ и то, что срок ещё не истёк."""
        raw = self.cleaned_data["expiry"].strip()
        try:
            month_text, year_text = raw.split("/")
            month = int(month_text)
            year = 2000 + int(year_text)
            # datetime сам бросит ValueError, если месяц вне 1..12.
            valid_until = datetime(year, month, 1)
        except (ValueError, TypeError):
            raise forms.ValidationError("Укажи срок в формате ММ/ГГ.")

        now = datetime.now()
        # Срок действия карты — до последнего дня указанного месяца.
        if (valid_until.year, valid_until.month) < (now.year, now.month):
            raise forms.ValidationError("Укажи текущий или будущий месяц.")
        return f"{month:02d}/{year % 100:02d}"

    def clean_cvc(self) -> str:
        """CVC — ровно три цифры."""
        digits = self.cleaned_data["cvc"].strip()
        if len(digits) != 3 or not digits.isdigit():
            raise forms.ValidationError("Введи три цифры CVC.")
        return digits


class PinForm(forms.Form):
    """Закрепление талисмана в слоте витрины профиля.

    Список допустимых талисманов не постоянный: он зависит от того, что
    игрок купил. Поэтому варианты подставляет view при создании формы —
    см. PinForm.__init__ и аргумент owned.
    """

    slot = forms.ChoiceField(
        choices=[(slot, f"Слот {slot}") for slot in constants.PIN_SLOTS],
        widget=forms.HiddenInput,
    )
    talisman = forms.ChoiceField(
        label="Талисман",
        required=False,
        choices=[("", "Снять талисман")],
    )

    def __init__(self, *args, owned=None, **kwargs):
        """Принимает список купленных талисманов и строит варианты выбора."""
        super().__init__(*args, **kwargs)
        options = [("", "Снять талисман")]
        for talisman in owned or []:
            options.append((talisman.pk, talisman.name))
        # choices — атрибут поля, а не формы.
        self.fields["talisman"].choices = options


class WishForm(forms.Form):
    """Новое желание."""

    body = forms.CharField(
        label="Желание",
        max_length=500,
        widget=forms.Textarea(
            attrs={"rows": 3, "maxlength": 500, "placeholder": "Чего ты хочешь?"}
        ),
    )


class SupportWishForm(forms.Form):
    """Поддержка чужого желания удачей."""

    amount = forms.IntegerField(
        label="Сколько удачи",
        min_value=1,
        max_value=constants.MAX_AMOUNT,
        widget=forms.NumberInput(attrs={"min": 1, "step": 1}),
    )
    note = forms.CharField(
        label="Записка",
        required=False,
        max_length=constants.MAX_NOTE,
        widget=forms.TextInput(attrs={"maxlength": constants.MAX_NOTE}),
    )
    request_id = forms.UUIDField(
        widget=forms.HiddenInput, initial=uuid.uuid4, required=False
    )


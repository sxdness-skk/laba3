"""Тесты форм: проверка данных до попадания в базу.

Форма — первый рубеж валидации. Эти тесты показывают, какие сообщения
получает игрок, если ввёл что-то не то.
"""
import uuid
from datetime import date, timedelta

from django.test import TestCase

from garden.forms import (
    DrawForm,
    PinForm,
    RegisterForm,
    SendEnvelopeForm,
    TopUpForm,
    WishForm,
)
from garden.models import Talisman, User


class RegisterFormTests(TestCase):
    """Регистрация: почта, имя и пароль."""

    def base_data(self, **overrides):
        data = {
            "display_name": "Сакура",
            "email": "sakura@example.com",
            "password1": "Tr9#qwePLM",
            "password2": "Tr9#qwePLM",
        }
        data.update(overrides)
        return data

    def test_valid_form(self):
        form = RegisterForm(data=self.base_data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_email_lowercased(self):
        form = RegisterForm(data=self.base_data(email="Sakura@Example.COM"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["email"], "sakura@example.com")

    def test_duplicate_email_ignoring_case(self):
        User.objects.create_user(email="sakura@example.com", display_name="Уже есть",
                                 password="Passw0rd!23")
        form = RegisterForm(data=self.base_data(email="SAKURA@example.com"))
        self.assertFalse(form.is_valid())
        self.assertIn("уже зарегистрирован", str(form.errors["email"]))

    def test_short_password_rejected(self):
        form = RegisterForm(data=self.base_data(password1="123", password2="123"))
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_password_mismatch(self):
        form = RegisterForm(
            data=self.base_data(password1="Tr9#qwePLM", password2="Tr9#qwePLX")
        )
        self.assertFalse(form.is_valid())

    def test_blank_name_rejected(self):
        form = RegisterForm(data=self.base_data(display_name="   "))
        self.assertFalse(form.is_valid())
        self.assertIn("display_name", form.errors)


class TopUpFormTests(TestCase):
    """Демо-карта: формат и срок действия."""

    def valid_expiry(self) -> str:
        """Месяц через два: заведомо действующий срок."""
        month = date.today().replace(day=1) + timedelta(days=40)
        return month.strftime("%m/%y")

    def data(self, **overrides):
        payload = {
            "package": "500",
            "card_number": "4242 4242 4242 4242",
            "expiry": self.valid_expiry(),
            "cvc": "123",
            "request_id": str(uuid.uuid4()),
        }
        payload.update(overrides)
        return payload

    def test_valid(self):
        form = TopUpForm(data=self.data())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["card_number"], "4242424242424242")
        self.assertEqual(form.cleaned_data["package"], 500)

    def test_card_number_requires_16_digits(self):
        form = TopUpForm(data=self.data(card_number="4242 4242"))
        self.assertFalse(form.is_valid())
        self.assertIn("16 цифр", str(form.errors["card_number"]))

    def test_unknown_package(self):
        form = TopUpForm(data=self.data(package="750"))
        self.assertFalse(form.is_valid())
        self.assertIn("package", form.errors)

    def test_expired_card(self):
        form = TopUpForm(data=self.data(expiry="01/20"))
        self.assertFalse(form.is_valid())
        self.assertIn("текущий или будущий", str(form.errors["expiry"]))

    def test_bad_expiry_format(self):
        form = TopUpForm(data=self.data(expiry="13/30"))
        self.assertFalse(form.is_valid())
        self.assertIn("ММ/ГГ", str(form.errors["expiry"]))

    def test_cvc_three_digits(self):
        form = TopUpForm(data=self.data(cvc="12"))
        self.assertFalse(form.is_valid())
        self.assertIn("три цифры", str(form.errors["cvc"]))


class SendEnvelopeFormTests(TestCase):
    """Конверт: получатель, сумма, записка."""

    def setUp(self):
        self.recipient = User.objects.create_user(
            email="r@example.com", display_name="Получатель", password="Passw0rd!23"
        )

    def data(self, **overrides):
        payload = {
            "recipient": self.recipient.pk,
            "amount": "10",
            "note": "Удачи",
            "request_id": str(uuid.uuid4()),
        }
        payload.update(overrides)
        return payload

    def test_valid(self):
        form = SendEnvelopeForm(data=self.data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_amount_must_be_positive(self):
        form = SendEnvelopeForm(data=self.data(amount="0"))
        self.assertFalse(form.is_valid())

    def test_note_trimmed(self):
        form = SendEnvelopeForm(data=self.data(note="  привет  "))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["note"], "привет")

    def test_note_too_long(self):
        form = SendEnvelopeForm(data=self.data(note="я" * 281))
        self.assertFalse(form.is_valid())

    def test_bad_uuid(self):
        form = SendEnvelopeForm(data=self.data(recipient="not-a-uuid"))
        self.assertFalse(form.is_valid())
        self.assertIn("recipient", form.errors)


class PinFormTests(TestCase):
    """Слот витрины: варианты зависят от купленных талисманов."""

    def test_choices_built_from_owned(self):
        owned = list(Talisman.objects.filter(pk__in=["cat", "frog"]))
        form = PinForm(owned=owned)
        values = [value for value, _ in form.fields["talisman"].choices]
        self.assertIn("", values)       # «Снять талисман»
        self.assertIn("cat", values)
        self.assertIn("frog", values)
        self.assertNotIn("jade", values)

    def test_clear_slot(self):
        form = PinForm(data={"slot": "1", "talisman": ""}, owned=[])
        self.assertTrue(form.is_valid(), form.errors)

    def test_slot_must_be_1_to_3(self):
        form = PinForm(data={"slot": "4", "talisman": ""}, owned=[])
        self.assertFalse(form.is_valid())


class SimpleFormsTests(TestCase):
    """Мелкие формы: выбор листка и текст желания."""

    def test_draw_form_accepts_empty_slip(self):
        # Поле необязательное: даже если скрипт не успел подставить номер,
        # форма останется валидной.
        form = DrawForm(data={})
        self.assertTrue(form.is_valid())

    def test_wish_form_checks_max_length(self):
        form = WishForm(data={"body": "я" * 501})
        self.assertFalse(form.is_valid())

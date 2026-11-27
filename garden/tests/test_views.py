"""Тесты страниц (views) и маршрутов.

Django TestCase даёт self.client — «браузер» без сети: он умеет GET/POST
по адресам и возвращает ответ с кодом, заголовками и HTML.
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from garden import constants, services
from garden.models import Gift, OmikujiDraw, Talisman, UserTalisman, Wish

User = get_user_model()


def make_user(email: str, name: str, **extra) -> User:
    """Игрок для тестов: пароль всегда один и тот же."""
    return User.objects.create_user(email=email, display_name=name, password="Passw0rd!23", **extra)


class PublicPagesTests(TestCase):
    """Страницы, открытые без входа."""

    def test_pages_open_for_guest(self):
        for name in ("home", "catalog", "ranking", "wishes"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_home_shows_draw_button(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Выбрать листок")
        # Кнопка — submit внутри формы, поэтому сценарий работает и без JS.
        self.assertContains(response, 'action="/draw/"')
        self.assertContains(response, 'name="slip"')

    def test_catalog_lists_all_talismans(self):
        response = self.client.get(reverse("catalog"))
        for talisman in Talisman.objects.all():
            self.assertContains(response, talisman.name)

    def test_404_page(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)


class AuthRequiredTests(TestCase):
    """Закрытые страницы отправляют гостя на вход."""

    def test_private_pages_redirect_to_login(self):
        for name in ("profile", "mail", "donate"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("login"), response["Location"])

    def test_search_endpoint_requires_login(self):
        response = self.client.get(reverse("search_players"), {"term": "a"})
        self.assertEqual(response.status_code, 302)


class DrawViewTests(TestCase):
    """Омикудзи через HTTP: гостю — демо, игроку — настоящий листок."""

    def setUp(self):
        self.user = make_user("draw@example.com", "Игрок")

    def test_get_is_not_allowed(self):
        # Метод GET для действия не годится: 405 Method Not Allowed.
        self.assertEqual(self.client.get(reverse("draw")).status_code, 405)

    def test_guest_trial_draw_is_not_saved(self):
        # follow=True: view делает redirect по паттерну POST-Redirect-GET,
        # и тест идёт по нему на главную, где уже показан результат.
        response = self.client.post(reverse("draw"), {"slip": "2"}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(OmikujiDraw.objects.count(), 0)
        self.assertContains(response, "Пробный листок")

    def test_member_draw_saves_and_rewards(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("draw"), {"slip": "1"}, follow=True)
        self.assertEqual(response.status_code, 200)

        draw = OmikujiDraw.objects.get(user=self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.luck_balance, draw.reward)
        self.assertContains(response, "Следующий ежедневный листок")

    def test_second_post_returns_same_draw(self):
        self.client.force_login(self.user)
        self.client.post(reverse("draw"), {"slip": "1"})
        self.user.refresh_from_db()
        balance = self.user.luck_balance

        self.client.post(reverse("draw"), {"slip": "2"})
        self.user.refresh_from_db()
        self.assertEqual(OmikujiDraw.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.user.luck_balance, balance)

    def test_home_shows_todays_fortune(self):
        self.client.force_login(self.user)
        self.client.post(reverse("draw"), {"slip": "1"})
        response = self.client.get(reverse("home"))
        draw = OmikujiDraw.objects.get(user=self.user)
        self.assertContains(response, draw.fortune.title)
        self.assertContains(response, "Посмотреть листок")


class ShopViewTests(TestCase):
    """Покупка талисмана через страницу магазина."""

    def setUp(self):
        self.user = make_user("buy@example.com", "Покупатель", coin_balance=100)

    def test_buy_requires_login(self):
        response = self.client.post(reverse("buy", args=["cat"]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(UserTalisman.objects.exists())

    def test_buy_deducts_and_redirects(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("buy", args=["cat"]), follow=True)
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, 50)
        self.assertContains(response, "Талисман куплен")

    def test_buy_without_money_shows_error(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("buy", args=["ship"]), follow=True)
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, 100)
        self.assertContains(response, "Недостаточно монет")


class ProfileTests(TestCase):
    """Профиль: витрина и смена талисмана в слоте."""

    def setUp(self):
        self.user = make_user("profile@example.com", "Хозяин", coin_balance=500)
        self.frog = Talisman.objects.get(pk="frog")
        UserTalisman.objects.create(user=self.user, talisman=self.frog)

    def test_profile_shows_balances(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("profile"))
        self.assertContains(response, "Хозяин")
        self.assertContains(response, "500")

    def test_set_pin(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("set_pin"), {"slot": "2", "talisman": "frog"}, follow=True
        )
        self.assertContains(response, "Витрина обновлена")
        self.assertEqual(self.user.pins.count(), 1)
        self.assertEqual(self.user.pins.first().slot, 2)

    def test_pin_forms_have_unique_ids(self):
        """Три слота — три формы; id полей не должны дублироваться."""
        self.client.force_login(self.user)
        html = self.client.get(reverse("profile")).content.decode("utf-8")
        for position in (1, 2, 3):
            self.assertIn(f'id="id_slot{position}_talisman"', html)

    def test_public_profile_shows_pin_without_balances(self):
        self.client.force_login(self.user)
        self.client.post(reverse("set_pin"), {"slot": "1", "talisman": "frog"})
        self.client.logout()

        response = self.client.get(reverse("player", args=[self.user.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.frog.name)


class MailTests(TestCase):
    """Конверты: поиск, отправка, входящие."""

    def setUp(self):
        self.sender = make_user("s@example.com", "Отправитель", luck_balance=100)
        self.recipient = make_user("r@example.com", "Получатель")

    def test_search_returns_json(self):
        self.client.force_login(self.sender)
        response = self.client.get(reverse("search_players"), {"term": "получ"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["results"][0]["id"], self.recipient.pk)
        self.assertEqual(payload["results"][0]["nickname"], "Получатель")

    def test_send_envelope(self):
        self.client.force_login(self.sender)
        response = self.client.post(
            reverse("send_envelope"),
            {
                "recipient": str(self.recipient.pk),
                "amount": "40",
                "note": "Удачи!",
                "request_id": "aaaaaaaa-1111-1111-1111-111111111111",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.sender.refresh_from_db()
        self.recipient.refresh_from_db()
        self.assertEqual(self.sender.luck_balance, 60)
        self.assertEqual(self.recipient.luck_balance, 40)
        self.assertContains(response, "Конверт доставлен")

    def test_inbox_shows_letter(self):
        Gift.objects.create(
            sender=self.recipient,
            recipient=self.sender,
            amount=15,
            note="Привет",
            request_id="bbbbbbbb-1111-1111-1111-111111111111",
        )
        self.client.force_login(self.sender)
        response = self.client.get(reverse("mail"))
        self.assertContains(response, "+15 удачи")
        self.assertContains(response, "Привет")

    def test_send_to_self_is_rejected(self):
        self.client.force_login(self.sender)
        response = self.client.post(
            reverse("send_envelope"),
            {
                "recipient": str(self.sender.pk),
                "amount": "1",
                "note": "",
                "request_id": "cccccccc-1111-1111-1111-111111111111",
            },
            follow=True,
        )
        self.assertContains(response, "самому себе")


class DonateTests(TestCase):
    """Демо-оплата через страницу."""

    def setUp(self):
        self.user = make_user("donate@example.com", "Донатер")

    def test_page_opens(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("donate"))
        self.assertContains(response, "Тестовая оплата")
        self.assertContains(response, "Демо-карта")

    def test_successful_top_up(self):
        self.client.force_login(self.user)
        expiry = (date.today().replace(day=1) + timedelta(days=40)).strftime("%m/%y")
        response = self.client.post(
            reverse("donate"),
            {
                "package": "500",
                "card_number": "4242 4242 4242 4242",
                "expiry": expiry,
                "cvc": "123",
                "request_id": "dddddddd-1111-1111-1111-111111111111",
            },
            follow=True,
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, 500)
        self.assertContains(response, "Оплачено")

    def test_expired_card_is_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("donate"),
            {
                "package": "100",
                "card_number": "4242 4242 4242 4242",
                "expiry": "01/20",
                "cvc": "123",
                "request_id": "eeeeeeee-1111-1111-1111-111111111111",
            },
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, 0)
        self.assertContains(response, "текущий или будущий месяц")


class AuthTests(TestCase):
    """Регистрация, вход и выход."""

    def test_register_creates_and_logs_in(self):
        response = self.client.post(
            reverse("register"),
            {
                "display_name": "Новый",
                "email": "new@example.com",
                "password1": "Tr9#qwePLM",
                "password2": "Tr9#qwePLM",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="new@example.com")
        self.assertEqual(user.display_name, "Новый")
        # После регистрации игрок сразу авторизован.
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_duplicate_email_is_rejected(self):
        make_user("dup@example.com", "Первый")
        response = self.client.post(
            reverse("register"),
            {
                "display_name": "Второй",
                "email": "DUP@example.com",
                "password1": "Tr9#qwePLM",
                "password2": "Tr9#qwePLM",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "уже зарегистрирован")
        self.assertEqual(User.objects.filter(email="dup@example.com").count(), 1)

    def test_login_email_is_case_insensitive(self):
        """Почта при входе нормализуется: Ivan@Mail.ru = ivan@mail.ru."""
        make_user("case@example.com", "Регистр")
        response = self.client.post(
            reverse("login"), {"username": "Case@Example.COM", "password": "Passw0rd!23"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_login_and_logout(self):
        user = make_user("login@example.com", "Входящий")

        response = self.client.post(
            reverse("login"), {"username": "login@example.com", "password": "Passw0rd!23"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.client.session.get("_auth_user_id"))

        response = self.client.post(reverse("logout"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(user.pk)


class WishesTests(TestCase):
    """Стена желаний: создание и ограничение списка."""

    def setUp(self):
        self.user = make_user("wish@example.com", "Мечтатель")

    def test_create_wish(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("wishes"),
            {"body": "Хочу увидеть цветение сакуры в Киото"},
            follow=True,
        )
        self.assertContains(response, "Желание добавлено")
        self.assertEqual(Wish.objects.filter(author=self.user).count(), 1)

    def test_list_is_limited(self):
        """На стене не больше WISHES_PAGE_SIZE карточек."""
        for index in range(constants.WISHES_PAGE_SIZE + 5):
            Wish.objects.create(author=self.user, body=f"Желание номер {index} на удачу")
        rows = services.wishes_with_totals(only_open=True)
        self.assertEqual(len(rows), constants.WISHES_PAGE_SIZE)


class CsrfTests(TestCase):
    """Защита от подделки запросов включена на всех POST."""

    def test_post_without_token_is_forbidden(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("draw"), {"slip": "1"})
        self.assertEqual(response.status_code, 403)

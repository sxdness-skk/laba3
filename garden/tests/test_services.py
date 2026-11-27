"""Тесты игровых правил: омикудзи, конверты, покупки, витрина, рейтинг.

Проверяем именно сервисы (services.py): им не нужен HTTP, поэтому тесты
получаются короткими и проверяют чистую логику.
"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from garden import constants, services
from garden.models import (
    Gift,
    OmikujiDraw,
    ProfilePin,
    Talisman,
    UserTalisman,
    Wish,
)

User = get_user_model()


def make_user(email: str, name: str, **extra) -> User:
    """Создаёт игрока с предсказуемой почтой и именем."""
    return User.objects.create_user(email=email, display_name=name, password="Passw0rd!23", **extra)


class DrawTests(TestCase):
    """Вытягивание листка: награда, повтор, смена дня."""

    def setUp(self):
        self.user = make_user("draw@example.com", "Игрок")

    def test_draw_adds_reward_and_creates_record(self):
        draw = services.draw_today(self.user)
        self.user.refresh_from_db()
        # Награда — одно из четырёх значений, и она же попала в баланс.
        self.assertIn(draw.reward, [fortune.reward for fortune in constants.FORTUNES.values()])
        self.assertEqual(self.user.luck_balance, draw.reward)
        self.assertEqual(OmikujiDraw.objects.filter(user=self.user).count(), 1)

    def test_second_draw_same_day_returns_same_without_reward(self):
        first = services.draw_today(self.user)
        self.user.refresh_from_db()
        balance_after_first = self.user.luck_balance

        second = services.draw_today(self.user)
        self.user.refresh_from_db()

        # Тот же самый листок и никакого повторного начисления.
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(second.outcome, first.outcome)
        self.assertEqual(self.user.luck_balance, balance_after_first)

    @patch("garden.services.today_in_garden", return_value=date(2030, 1, 1))
    def test_new_day_gives_new_draw(self, _patched):
        first = services.draw_today(self.user)
        with patch("garden.services.today_in_garden", return_value=date(2030, 1, 2)):
            second = services.draw_today(self.user)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(OmikujiDraw.objects.filter(user=self.user).count(), 2)

    def test_database_forbids_two_draws_per_day(self):
        services.draw_today(self.user)
        # Прямая вставка второй записи за тот же день должна упасть:
        # правило живёт в ограничении базы, а не только в коде.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OmikujiDraw.objects.create(
                    user=self.user,
                    day=services.today_in_garden(),
                    outcome="good",
                    reward=20,
                )

    def test_trial_draw_does_not_touch_balance(self):
        for _ in range(5):
            services.trial_fortune()
        self.user.refresh_from_db()
        self.assertEqual(self.user.luck_balance, 0)
        self.assertEqual(OmikujiDraw.objects.count(), 0)

    def test_fortune_payload_has_all_fields(self):
        draw = services.draw_today(self.user)
        fortune = draw.fortune
        self.assertTrue(fortune.sign)
        self.assertTrue(fortune.title)
        self.assertTrue(fortune.advice)
        self.assertGreater(fortune.reward, 0)


class EnvelopeTests(TestCase):
    """Красные конверты: перевод удачи и защита от двойного списания."""

    def setUp(self):
        self.sender = make_user("sender@example.com", "Отправитель", luck_balance=100)
        self.recipient = make_user("recipient@example.com", "Получатель")

    def test_transfer_moves_luck(self):
        services.send_envelope(
            sender=self.sender,
            recipient_id=self.recipient.pk,
            amount=30,
            note="Удачи на экзамене",
            request_id="11111111-1111-1111-1111-111111111111",
        )
        self.sender.refresh_from_db()
        self.recipient.refresh_from_db()
        self.assertEqual(self.sender.luck_balance, 70)
        self.assertEqual(self.recipient.luck_balance, 30)

    def test_same_token_is_idempotent(self):
        token = "22222222-2222-2222-2222-222222222222"
        for _ in range(3):
            services.send_envelope(
                sender=self.sender,
                recipient_id=self.recipient.pk,
                amount=10,
                note="",
                request_id=token,
            )
        self.sender.refresh_from_db()
        self.assertEqual(Gift.objects.count(), 1)
        self.assertEqual(self.sender.luck_balance, 90)

    def test_not_enough_luck(self):
        with self.assertRaisesMessage(services.DomainError, "Недостаточно удачи"):
            services.send_envelope(
                sender=self.sender,
                recipient_id=self.recipient.pk,
                amount=101,
                note="",
                request_id="33333333-3333-3333-3333-333333333333",
            )
        self.sender.refresh_from_db()
        self.assertEqual(self.sender.luck_balance, 100)

    def test_cannot_send_to_self(self):
        with self.assertRaisesMessage(services.DomainError, "самому себе"):
            services.send_envelope(
                sender=self.sender,
                recipient_id=self.sender.pk,
                amount=1,
                note="",
                request_id="44444444-4444-4444-4444-444444444444",
            )

    def test_note_limit(self):
        with self.assertRaisesMessage(services.DomainError, "280"):
            services.send_envelope(
                sender=self.sender,
                recipient_id=self.recipient.pk,
                amount=1,
                note="я" * 281,
                request_id="55555555-5555-5555-5555-555555555555",
            )

    def test_unknown_recipient(self):
        stranger = User.objects.create_user(
            email="ghost@example.com", display_name="Призрак", password="Passw0rd!23"
        )
        stranger_pk = stranger.pk
        stranger.delete()
        with self.assertRaisesMessage(services.DomainError, "не найден"):
            services.send_envelope(
                sender=self.sender,
                recipient_id=stranger_pk,
                amount=1,
                note="",
                request_id="66666666-6666-6666-6666-666666666666",
            )

    def test_database_forbids_gift_to_self(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Gift.objects.create(
                    sender=self.sender,
                    recipient=self.sender,
                    amount=5,
                    request_id="77777777-7777-7777-7777-777777777777",
                )

    def test_inbox_order_and_cursor(self):
        for index in range(3):
            Gift.objects.create(
                sender=self.recipient,
                recipient=self.sender,
                amount=index + 1,
                request_id=f"8888888{index}-8888-8888-8888-888888888888",
            )
        first_page = services.incoming_envelopes(self.sender, limit=2)
        self.assertEqual(len(first_page), 2)
        # Новые сверху: последний созданный конверт — первый в списке.
        self.assertEqual(first_page[0].amount, 3)
        older = services.incoming_envelopes(self.sender, before_id=first_page[-1].pk)
        self.assertEqual([gift.amount for gift in older], [1])


class ShopTests(TestCase):
    """Магазин: цена, скидка с талисманом «Цзинь чань», покупка."""

    def setUp(self):
        self.user = make_user("shop@example.com", "Покупатель", coin_balance=1000)

    def test_price_without_discount(self):
        talisman = Talisman.objects.get(pk="jade")
        self.assertEqual(services.price_for(self.user, talisman), 150)

    def test_price_with_discount(self):
        # Скидку даёт закреплённый в витрине талисман frog.
        frog = Talisman.objects.get(pk="frog")
        UserTalisman.objects.create(user=self.user, talisman=frog)
        ProfilePin.objects.create(user=self.user, slot=1, talisman=frog)

        self.assertTrue(services.has_discount(self.user))
        # 150 * 0.9 = 135, 50 * 0.9 = 45.
        self.assertEqual(services.price_for(self.user, Talisman.objects.get(pk="jade")), 135)
        self.assertEqual(services.price_for(self.user, Talisman.objects.get(pk="cat")), 45)

    def test_discount_needs_pin_not_just_purchase(self):
        frog = Talisman.objects.get(pk="frog")
        UserTalisman.objects.create(user=self.user, talisman=frog)
        self.assertFalse(services.has_discount(self.user))

    def test_buy_deducts_coins(self):
        self.assertTrue(services.buy_talisman(user=self.user, code="cat"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, 950)
        self.assertTrue(
            UserTalisman.objects.filter(user=self.user, talisman_id="cat").exists()
        )

    def test_buy_twice_returns_false(self):
        services.buy_talisman(user=self.user, code="cat")
        self.user.refresh_from_db()
        balance = self.user.coin_balance
        self.assertFalse(services.buy_talisman(user=self.user, code="cat"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.coin_balance, balance)

    def test_buy_without_money(self):
        poor = make_user("poor@example.com", "Бедный", coin_balance=10)
        with self.assertRaisesMessage(services.DomainError, "Недостаточно монет"):
            services.buy_talisman(user=poor, code="ship")
        self.assertFalse(UserTalisman.objects.filter(user=poor).exists())

    def test_unknown_talisman(self):
        with self.assertRaisesMessage(services.DomainError, "не найден"):
            services.buy_talisman(user=self.user, code="dragon")

    def test_shop_offers_mark_owned(self):
        services.buy_talisman(user=self.user, code="cat")
        offers = {offer["talisman"].pk: offer for offer in services.shop_offers(self.user)}
        self.assertTrue(offers["cat"]["owned"])
        self.assertFalse(offers["jade"]["owned"])
        # Гостю витрина отдаётся без признака владения и без скидки.
        guest = {offer["talisman"].pk: offer for offer in services.shop_offers(None)}
        self.assertFalse(guest["cat"]["owned"])


class PinTests(TestCase):
    """Витрина профиля: три слота, только купленные талисманы."""

    def setUp(self):
        self.user = make_user("pin@example.com", "Витрина", coin_balance=1000)
        self.cat = Talisman.objects.get(pk="cat")
        self.jade = Talisman.objects.get(pk="jade")
        UserTalisman.objects.create(user=self.user, talisman=self.cat)
        UserTalisman.objects.create(user=self.user, talisman=self.jade)

    def test_set_and_clear_slot(self):
        services.set_profile_pin(user=self.user, slot=1, code="cat")
        self.assertEqual(services.pins_by_slot(self.user)[1].pk, "cat")

        services.set_profile_pin(user=self.user, slot=1, code=None)
        self.assertNotIn(1, services.pins_by_slot(self.user))

    def test_replace_talisman_in_slot(self):
        services.set_profile_pin(user=self.user, slot=1, code="cat")
        services.set_profile_pin(user=self.user, slot=1, code="jade")
        pins = services.pins_by_slot(self.user)
        self.assertEqual(pins[1].pk, "jade")
        self.assertEqual(ProfilePin.objects.filter(user=self.user).count(), 1)

    def test_same_talisman_moves_between_slots(self):
        services.set_profile_pin(user=self.user, slot=1, code="cat")
        services.set_profile_pin(user=self.user, slot=2, code="cat")
        pins = services.pins_by_slot(self.user)
        self.assertNotIn(1, pins)
        self.assertEqual(pins[2].pk, "cat")

    def test_cannot_pin_unowned_talisman(self):
        with self.assertRaisesMessage(services.DomainError, "Сначала купи"):
            services.set_profile_pin(user=self.user, slot=1, code="frog")

    def test_invalid_slot(self):
        for slot in (0, 4, -1):
            with self.assertRaisesMessage(services.DomainError, "Недоступный слот"):
                services.set_profile_pin(user=self.user, slot=slot, code="cat")


class TopUpTests(TestCase):
    """Демо-оплата: зачисление монет и идемпотентность."""

    def setUp(self):
        self.user = make_user("pay@example.com", "Платёж")

    def test_top_up_adds_coins(self):
        created = services.demo_top_up(
            user=self.user, coins=500, request_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        )
        self.user.refresh_from_db()
        self.assertTrue(created)
        self.assertEqual(self.user.coin_balance, 500)

    def test_same_token_charges_once(self):
        token = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
        first = services.demo_top_up(user=self.user, coins=100, request_id=token)
        second = services.demo_top_up(user=self.user, coins=100, request_id=token)
        self.user.refresh_from_db()
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(self.user.coin_balance, 100)

    def test_unknown_package(self):
        with self.assertRaisesMessage(services.DomainError, "пакет"):
            services.demo_top_up(
                user=self.user, coins=999, request_id="cccccccc-cccc-cccc-cccc-cccccccccccc"
            )


class RankingTests(TestCase):
    """Рейтинг щедрости: подарки + поддержка желаний, порядок, лимит."""

    def setUp(self):
        self.generous = make_user("g@example.com", "Щедрый", luck_balance=500)
        self.kind = make_user("k@example.com", "Добрый", luck_balance=500)
        self.quiet = make_user("q@example.com", "Тихий")
        self.needy = make_user("n@example.com", "Мечтатель")

    def test_ranking_sums_gifts_and_supports(self):
        Gift.objects.create(
            sender=self.generous,
            recipient=self.quiet,
            amount=100,
            request_id="dddddddd-dddd-dddd-dddd-dddddddddddd",
        )
        wish = Wish.objects.create(author=self.needy, body="Хочу сдать сессию без долгов")
        services.support_wish(
            supporter=self.kind,
            wish_id=wish.pk,
            amount=40,
            note="Держись",
            request_id="eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
        )

        rows = services.generosity_ranking()
        totals = {row["user"].pk: row["total"] for row in rows}
        self.assertEqual(totals[self.generous.pk], 100)
        self.assertEqual(totals[self.kind.pk], 40)
        # Порядок: больше всех подарил — первый.
        self.assertEqual(rows[0]["user"].pk, self.generous.pk)
        self.assertNotIn(self.quiet.pk, totals)

    def test_ranking_is_empty_without_gifts(self):
        self.assertEqual(services.generosity_ranking(), [])

    def test_ranking_limit(self):
        for index in range(5):
            user = make_user(f"u{index}@example.com", f"Игрок {index}", luck_balance=10)
            Gift.objects.create(
                sender=user,
                recipient=self.quiet,
                amount=index + 1,
                request_id=f"{index}0000000-0000-0000-0000-000000000000",
            )
        self.assertEqual(len(services.generosity_ranking(limit=3)), 3)


class SearchTests(TestCase):
    """Поиск игроков по имени."""

    def setUp(self):
        self.viewer = make_user("viewer@example.com", "Ищущий")
        self.match = make_user("match@example.com", "Анна Мария")

    def test_finds_by_part_of_name_ignoring_case(self):
        found = services.find_players("анна", viewer=self.viewer)
        self.assertEqual([user.pk for user in found], [self.match.pk])

    def test_excludes_viewer(self):
        found = services.find_players("Ищущий", viewer=self.viewer)
        self.assertNotIn(self.viewer.pk, [user.pk for user in found])

    def test_empty_term(self):
        self.assertEqual(services.find_players("", viewer=self.viewer), [])
        self.assertEqual(services.find_players("   ", viewer=self.viewer), [])

    def test_term_longer_than_limit(self):
        self.assertEqual(services.find_players("я" * 33, viewer=self.viewer), [])


class WishTests(TestCase):
    """Желания: создание и поддержка."""

    def setUp(self):
        self.author = make_user("author@example.com", "Автор")
        self.supporter = make_user("support@example.com", "Помощник", luck_balance=100)

    def test_create_wish_validates_length(self):
        with self.assertRaisesMessage(services.DomainError, "подробнее"):
            services.create_wish(author=self.author, body="коротко")

        wish = services.create_wish(author=self.author, body="Хочу выучить японский язык")
        self.assertEqual(wish.status, Wish.Status.OPEN)

    def test_support_moves_luck_and_is_idempotent(self):
        wish = Wish.objects.create(author=self.author, body="Хочу поехать в Киото весной")
        token = "ffffffff-ffff-ffff-ffff-ffffffffffff"
        for _ in range(2):
            services.support_wish(
                supporter=self.supporter,
                wish_id=wish.pk,
                amount=25,
                note="",
                request_id=token,
            )
        self.supporter.refresh_from_db()
        self.author.refresh_from_db()
        self.assertEqual(self.supporter.luck_balance, 75)
        self.assertEqual(self.author.luck_balance, 25)

    def test_cannot_support_own_wish(self):
        wish = Wish.objects.create(author=self.author, body="Своё желание на удачу")
        with self.assertRaisesMessage(services.DomainError, "Своё желание"):
            services.support_wish(
                supporter=self.author,
                wish_id=wish.pk,
                amount=5,
                note="",
                request_id="99999999-9999-9999-9999-999999999999",
            )

    def test_cannot_support_fulfilled_wish(self):
        wish = Wish.objects.create(
            author=self.author, body="Уже исполнилось", status=Wish.Status.FULFILLED
        )
        with self.assertRaisesMessage(services.DomainError, "исполнено"):
            services.support_wish(
                supporter=self.supporter,
                wish_id=wish.pk,
                amount=5,
                note="",
                request_id="12345678-1234-1234-1234-123456789012",
            )


class TodayTests(TestCase):
    """Проверка даты: «сегодня» считается по Владивостоку."""

    def test_today_is_date(self):
        self.assertIsInstance(services.today_in_garden(), date)

"""Игровая логика «Сада удачи» — «сердце» приложения.

В исходной версии на JavaScript вся эта логика лежала в SQL-функциях
Supabase (draw_today, send_envelope, buy_talisman, shop_offers и др.),
то есть выполнялась внутри базы данных. В Django-версии такие правила
перенесены в отдельный модуль сервисов: views.py принимает HTTP-запрос,
проверяет форму и вызывает функцию отсюда, а та уже работает с моделями.

Зачем отдельный слой:
  * одно правило живёт в одном месте — его вызывают и страница, и админка,
    и автотесты;
  * транзакции и блокировки описаны рядом с правилом, а не размазаны по view;
  * view остаётся коротким: «проверил форму → вызвал сервис → показал ответ».

Все изменяющие функции помечены @transaction.atomic: либо выполняются все
запросы к базе, либо ни один. Денежные операции дополнительно берут
select_for_update() — блокировку строки игрока до конца транзакции,
иначе два одновременных запроса могут списать удачу дважды.

Важное ограничение SQLite: строковых блокировок (SELECT ... FOR UPDATE)
в ней нет, и Django молча превращает select_for_update() в обычный SELECT.
Поэтому на SQLite защита от гонок держится не на блокировках, а на
ограничениях схемы (UNIQUE-индексы, CHECK) и на условных UPDATE вроде
«списать, если хватает». На PostgreSQL или MySQL те же строки кода
начинают работать буквально — это и есть смысл ORM: код не меняется,
меняется уровень гарантий базы.
"""
from __future__ import annotations

import math
import random
import re
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum

from . import constants
from .models import (
    DemoPayment,
    Gift,
    OmikujiDraw,
    ProfilePin,
    Talisman,
    User,
    UserTalisman,
    Wish,
    WishSupport,
)

# Часовой пояс, по которому определяется «сегодня». Вынесен в константу,
# чтобы и сервис, и тесты считали день одинаково.
GARDEN_TZ = ZoneInfo("Asia/Vladivostok")


class DomainError(Exception):
    """Ошибка игрового правила с текстом, который можно показать игроку.

    Например: «Недостаточно удачи.» View ловит это исключение и выводит
    сообщение на странице, не превращаясь в ошибку 500.
    """


def today_in_garden() -> date:
    """Возвращает сегодняшнюю дату по Владивостоку.

    Важно не использовать date.today(): сервер может стоять в UTC, и тогда
    «сегодня» для игрока начнётся не в полночь по Владивостоку.
    """
    return datetime.now(GARDEN_TZ).date()


def random_fortune() -> tuple[str, int]:
    """Выбирает случайный исход омикудзи и его награду.

    random.choice по списку из четырёх ключей даёт равные шансы 25 %,
    как random()*4 в исходной SQL-функции.
    """
    code = random.choice(constants.FORTUNE_CODES)
    return code, constants.FORTUNES[code].reward


def trial_fortune() -> tuple[str, int]:
    """Пробный листок для гостя или для «поиграться» после дневного.

    Ничего не сохраняет и удачу не начисляет — это демонстрация механики.
    """
    return random_fortune()


@transaction.atomic
def draw_today(user: User) -> OmikujiDraw:
    """Выдаёт листок на сегодня или возвращает уже вытянутый.

    Порядок действий:
      1. блокируем строку игрока (select_for_update) — два вклада
         одновременно не смогут вытянуть два листка;
      2. ищем запись за сегодня;
      3. если её нет — создаём и начисляем удачу.
    Повторный вызов в тот же день вернёт тот же листок и ничего не добавит.
    """
    # Шаг 1. Блокировка: на PostgreSQL/MySQL вторая транзакция подождёт,
    # пока эта не завершится (на SQLite это no-op — там спасает UNIQUE ниже).
    User.objects.select_for_update().get(pk=user.pk)

    day = today_in_garden()
    code, reward = random_fortune()

    # Шаг 2-3. get_or_create полагается на уникальный индекс (user, day):
    # если запись уже есть, created=False и баланс не меняется.
    draw, created = OmikujiDraw.objects.get_or_create(
        user=user,
        day=day,
        defaults={"outcome": code, "reward": reward},
    )

    if created:
        # Начисляем награду одним UPDATE, не читая баланс в Python:
        # так операция атомарна даже при параллельных запросах.
        User.objects.filter(pk=user.pk).update(luck_balance=F("luck_balance") + reward)
        user.refresh_from_db(fields=["luck_balance"])

    return draw


def send_envelope(
    *,
    sender: User,
    recipient_id,
    amount: int,
    note: str,
    request_id,
) -> Gift:
    """Переводит удачу от игрока к игроку (красный конверт).

    Правила: получатель существует и это не сам отправитель, сумма больше
    нуля и не превышает баланс, записка не длиннее 280 символов.
    Повторная отправка с тем же request_id возвращает уже созданный конверт
    (идемпотентность): двойной клик не спишет удачу дважды.
    """
    if request_id is None:
        raise DomainError("Не удалось подтвердить операцию. Обнови страницу.")
    if amount is None or amount < 1:
        raise DomainError("Укажи сумму больше нуля.")
    if amount > constants.MAX_AMOUNT:
        raise DomainError("Слишком большая сумма.")

    note = (note or "").strip()
    if len(note) > constants.MAX_NOTE:
        raise DomainError(f"Записка длиннее {constants.MAX_NOTE} символов.")

    if str(recipient_id) == str(sender.pk):
        raise DomainError("Нельзя отправить конверт самому себе.")

    # Повтор запроса: конверт уже создан — просто возвращаем его.
    already = Gift.objects.filter(sender=sender, request_id=request_id).first()
    if already is not None:
        return already

    with transaction.atomic():
        # Блокируем оба счёта в предсказуемом порядке (по id), чтобы два
        # встречных перевода не заблокировали друг друга навсегда (дедлок).
        accounts = {
            account.pk: account
            for account in User.objects.select_for_update()
            .filter(pk__in=[sender.pk, recipient_id])
            .order_by("pk")
        }
        me = accounts.get(sender.pk)
        recipient = accounts.get(recipient_id)
        if me is None or recipient is None:
            raise DomainError("Получатель не найден.")

        # Сначала создаём запись конверта — во вложенной транзакции.
        # Вложенный atomic открывает точку сохранения (savepoint): если
        # уникальный индекс (sender, request_id) не пустит вставку, откатится
        # только она, а внешняя транзакция останется рабочей.
        # Порядок важен: перевод денег идёт ПОСЛЕ успешной вставки, иначе
        # при гонке удача ушла бы дважды — по разу из каждой транзакции.
        try:
            with transaction.atomic():
                gift = Gift.objects.create(
                    sender=me,
                    recipient=recipient,
                    amount=amount,
                    note=note,
                    request_id=request_id,
                )
        except IntegrityError:
            # Такой конверт уже создан параллельным запросом — возвращаем
            # его, ничего не списывая повторно.
            return Gift.objects.get(sender=sender, request_id=request_id)

        # Условный UPDATE: списываем только если удачи хватает.
        # Если строка не обновилась — баланс меньше суммы, и DomainError
        # откатит всю транзакцию вместе с только что созданной записью.
        withdrawn = User.objects.filter(
            pk=me.pk, luck_balance__gte=amount
        ).update(luck_balance=F("luck_balance") - amount)
        if not withdrawn:
            raise DomainError("Недостаточно удачи.")

        User.objects.filter(pk=recipient.pk).update(
            luck_balance=F("luck_balance") + amount
        )

    sender.refresh_from_db(fields=["luck_balance"])
    return gift


def incoming_envelopes(
    user: User, *, before_id: int | None = None, limit: int = constants.INBOX_PAGE_SIZE
) -> list[Gift]:
    """Возвращает входящие конверты, новые сверху.

    before_id — курсор постраничной загрузки: «показать более старые»
    передаёт id последнего показанного конверта, и выборка продолжается
    с места, а не заново.
    """
    queryset = (
        Gift.objects.filter(recipient=user)
        .select_related("sender")  # имя отправителя берём тем же запросом
        .order_by("-id")
    )
    if before_id:
        queryset = queryset.filter(id__lt=before_id)
    return list(queryset[:limit])


def find_players(term: str, *, viewer: User | None = None) -> list[User]:
    """Ищет игроков по части имени (без учёта регистра).

    Пустой запрос и запрос из одного пробела ничего не возвращают;
    сам ищущий из выдачи исключается — себе конверт не отправить.

    Почему iregex, а не icontains: в SQLite оператор LIKE (и функция lower)
    понимают только латиницу, поэтому «анна» не нашла бы «Анна». Регулярное
    выражение выполняется через Python re с флагом IGNORECASE и корректно
    сравнивает кириллицу. re.escape нужен, чтобы символы вроде «.» или «*»
    в запросе считались обычным текстом, а не шаблоном поиска.
    """
    term = (term or "").strip()
    if not 1 <= len(term) <= constants.MAX_SEARCH_TERM:
        return []

    queryset = User.objects.filter(display_name__iregex=re.escape(term))
    if viewer is not None and viewer.is_authenticated:
        queryset = queryset.exclude(pk=viewer.pk)
    return list(queryset.order_by("display_name", "id")[: constants.SEARCH_LIMIT])


def generosity_ranking(limit: int = constants.RANKING_LIMIT) -> list[dict]:
    """Строит рейтинг щедрости: подарки + поддержка желаний.

    Считаем двумя групповыми запросами (SUM по отправителям), затем
    складываем результаты в словарь {id игрока: сумма}. Так проще читать,
    чем один большой JOIN с UNION, и работает одинаково на любой СУБД.
    """
    totals: dict[int, int] = defaultdict(int)

    for row in Gift.objects.values("sender_id").annotate(total=Sum("amount")):
        totals[row["sender_id"]] += row["total"]
    for row in WishSupport.objects.values("supporter_id").annotate(total=Sum("amount")):
        totals[row["supporter_id"]] += row["total"]

    if not totals:
        return []

    # Один запрос за всеми игроками вместо N запросов в цикле.
    users = User.objects.in_bulk(list(totals))
    rows = [
        {"user": users[user_id], "total": total}
        for user_id, total in totals.items()
        if user_id in users
    ]
    # Сортировка как в исходном SQL: сумма по убыванию, затем имя, затем id.
    rows.sort(key=lambda row: (-row["total"], row["user"].display_name, row["user"].pk))
    return rows[:limit]


def has_discount(user: User) -> bool:
    """Есть ли у игрока активная скидка 10 % (талисман «Цзинь чань»)."""
    return ProfilePin.objects.filter(
        user=user, talisman_id=constants.DISCOUNT_TALISMAN
    ).exists()


def price_for(user: User, talisman: Talisman, *, discount: bool | None = None) -> int:
    """Цена талисмана для конкретного игрока с учётом скидки.

    math.ceil — как ceil() в исходной SQL-функции shop_offers():
    150 * 0,9 = 135, 50 * 0,9 = 45.

    Параметр discount позволяет посчитать признак скидки один раз на всю
    витрину: иначе каждый вызов делал бы собственный запрос к базе
    (проблема N+1) — шесть товаров, шесть лишних запросов.
    """
    if discount is None:
        discount = has_discount(user)
    if discount:
        return math.ceil(talisman.price * (100 - constants.DISCOUNT_PERCENT) / 100)
    return talisman.price


def shop_offers(user: User | None) -> list[dict]:
    """Готовит витрину магазина: товар, цена для игрока и признак «куплено»."""
    talismans = list(Talisman.objects.all())
    if user is None or not user.is_authenticated:
        return [
            {"talisman": talisman, "cost": talisman.price, "owned": False}
            for talisman in talismans
        ]

    # Один запрос на купленные и один на скидку — вместо запроса на товар.
    owned = set(
        UserTalisman.objects.filter(user=user).values_list("talisman_id", flat=True)
    )
    discount = has_discount(user)
    return [
        {
            "talisman": talisman,
            "cost": price_for(user, talisman, discount=discount),
            "owned": talisman.pk in owned,
        }
        for talisman in talismans
    ]


def buy_talisman(*, user: User, code: str) -> bool:
    """Покупает талисман за монеты. Возвращает True, если покупка состоялась.

    Уже купленный талисман не покупается повторно (возврат False без списания).
    Нехватка монет — DomainError.
    """
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)

        talisman = Talisman.objects.filter(pk=code).first()
        if talisman is None:
            raise DomainError("Талисман не найден.")
        if UserTalisman.objects.filter(user=user, talisman=talisman).exists():
            return False

        cost = price_for(user, talisman)
        paid = User.objects.filter(pk=user.pk, coin_balance__gte=cost).update(
            coin_balance=F("coin_balance") - cost
        )
        if not paid:
            raise DomainError("Недостаточно монет.")

        UserTalisman.objects.create(user=user, talisman=talisman)
        user.refresh_from_db(fields=["coin_balance"])
    return True


@transaction.atomic
def demo_top_up(*, user: User, coins: int, request_id) -> bool:
    """Зачисляет монеты за демо-платёж. Возвращает True, если зачисление новое.

    Токен запроса защищает от двойного нажатия «Оплатить»: платёж с тем же
    токеном не создаётся второй раз и монеты не начисляются повторно.
    """
    if coins not in constants.COIN_PACKAGES:
        raise DomainError("Выбери пакет монет.")
    if request_id is None:
        raise DomainError("Не удалось подтвердить оплату. Обнови страницу.")

    User.objects.select_for_update().get(pk=user.pk)
    payment, created = DemoPayment.objects.get_or_create(
        user=user, request_id=request_id, defaults={"package": coins}
    )
    if created:
        User.objects.filter(pk=user.pk).update(
            coin_balance=F("coin_balance") + payment.package
        )
        user.refresh_from_db(fields=["coin_balance"])
    return created


def set_profile_pin(*, user: User, slot: int, code: str | None) -> None:
    """Ставит талисман в слот витрины или очищает слот.

    slot — номер слота 1..3, code — код талисмана или None (снять).
    Правила: слот существует, талисман куплен, один талисман не может
    занимать два слота одновременно.
    """
    if slot not in constants.PIN_SLOTS:
        raise DomainError("Недоступный слот.")

    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)

        if code and not UserTalisman.objects.filter(
            user=user, talisman_id=code
        ).exists():
            raise DomainError("Сначала купи талисман.")

        # Удаляем то, что мешает: занятый слот и (если выбран талисман)
        # этот же талисман в другом слоте. Один DELETE вместо двух.
        conflict = Q(slot=slot)
        if code:
            conflict |= Q(talisman_id=code)
        ProfilePin.objects.filter(user=user).filter(conflict).delete()

        if code:
            ProfilePin.objects.create(user=user, slot=slot, talisman_id=code)


def pins_by_slot(user: User) -> dict[int, Talisman]:
    """Возвращает витрину игрока в виде {номер слота: талисман}."""
    return {
        pin.slot: pin.talisman
        for pin in ProfilePin.objects.filter(user=user).select_related("talisman")
    }


def create_wish(*, author: User, body: str) -> Wish:
    """Создаёт желание после проверки текста."""
    body = (body or "").strip()
    if len(body) < 10:
        raise DomainError("Опиши желание подробнее — минимум 10 символов.")
    if len(body) > 500:
        raise DomainError("Слишком длинное желание — максимум 500 символов.")
    return Wish.objects.create(author=author, body=body)


def support_wish(
    *, supporter: User, wish_id: int, amount: int, note: str, request_id
) -> WishSupport:
    """Поддерживает чужое желание, переводя автору удачу.

    Правила те же, что у конверта: сумма положительная, удачи хватает,
    повтор с тем же токеном не списывает второй раз. Своё желание
    поддерживать нельзя — это был бы перевод самому себе.
    """
    if request_id is None:
        raise DomainError("Не удалось подтвердить операцию. Обнови страницу.")
    if amount is None or amount < 1:
        raise DomainError("Укажи сумму больше нуля.")
    note = (note or "").strip()
    if len(note) > constants.MAX_NOTE:
        raise DomainError(f"Записка длиннее {constants.MAX_NOTE} символов.")

    already = WishSupport.objects.filter(
        supporter=supporter, request_id=request_id
    ).first()
    if already is not None:
        return already

    with transaction.atomic():
        wish = Wish.objects.select_related("author").filter(pk=wish_id).first()
        if wish is None:
            raise DomainError("Желание не найдено.")
        if wish.status != Wish.Status.OPEN:
            raise DomainError("Это желание уже исполнено.")
        if wish.author_id == supporter.pk:
            raise DomainError("Своё желание поддерживать не нужно.")

        accounts = {
            account.pk: account
            for account in User.objects.select_for_update()
            .filter(pk__in=[supporter.pk, wish.author_id])
            .order_by("pk")
        }
        me = accounts.get(supporter.pk)
        author = accounts.get(wish.author_id)
        if me is None or author is None:
            raise DomainError("Автор желания не найден.")

        # Как и в send_envelope: сначала запись (в savepoint), потом перевод.
        # Если вставка упрётся в уникальный индекс — параллельный запрос уже
        # всё сделал, откатываем только вставку и возвращаем его результат.
        try:
            with transaction.atomic():
                support = WishSupport.objects.create(
                    wish=wish,
                    supporter=me,
                    amount=amount,
                    note=note,
                    request_id=request_id,
                )
        except IntegrityError:
            return WishSupport.objects.get(
                supporter=supporter, request_id=request_id
            )

        withdrawn = User.objects.filter(pk=me.pk, luck_balance__gte=amount).update(
            luck_balance=F("luck_balance") - amount
        )
        if not withdrawn:
            raise DomainError("Недостаточно удачи.")
        User.objects.filter(pk=author.pk).update(
            luck_balance=F("luck_balance") + amount
        )

    supporter.refresh_from_db(fields=["luck_balance"])
    return support


def wishes_with_totals(*, only_open: bool = True) -> list[dict]:
    """Список желаний с суммой собранной поддержки.

    annotate(Sum) превращается в SQL GROUP BY: один запрос на весь список.
    Список ограничен: стена желаний не рассчитана на тысячи карточек.
    """
    queryset = Wish.objects.select_related("author").annotate(
        total_support=Sum("supports__amount")
    )
    if only_open:
        queryset = queryset.filter(status=Wish.Status.OPEN)
    return [
        {"wish": wish, "total": wish.total_support or 0}
        for wish in queryset[: constants.WISHES_PAGE_SIZE]
    ]

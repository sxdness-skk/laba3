"""View-функции приложения — слой C (контроллер) в архитектуре MVC.

Каждая функция получает HttpRequest и возвращает HttpResponse (обычно
отрендеренный шаблон). Работа view устроена одинаково:

    1. собрать данные через services/модели;
    2. если пришёл POST — проверить форму и вызвать сервис;
    3. положить результат в контекст и отдать шаблон.

Никакой игровой логики здесь нет: правила живут в services.py. View знает
только про HTTP — про коды ответов, редиректы и сообщения пользователю.
"""
from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import FormView

from . import constants, services
from .forms import (
    DrawForm,
    PinForm,
    RegisterForm,
    SearchForm,
    SendEnvelopeForm,
    SupportWishForm,
    TopUpForm,
    WishForm,
)
from .models import Gift, OmikujiDraw, Talisman, User


def _result_payload(fortune, *, reward, saved: bool, slip: str) -> dict:
    """Собирает данные для диалога с результатом омикудзи.

    Один и тот же формат используют и «сегодняшний листок», и пробный:
    шаблон не думает о том, откуда взялось предсказание.
    """
    return {
        "code": fortune.code,
        "sign": fortune.sign,
        "title": fortune.title,
        "advice": fortune.advice,
        "reward": reward,
        "saved": saved,
        # Номер открытого листка (1–3) нужен только для анимации.
        "slip": slip,
    }


def _home_context(request) -> dict:
    """Собирает контекст главной страницы.

    Контекст — обычный словарь, который Django передаёт в шаблон. Ключи
    этого словаря и есть «переменные», доступные в HTML через {{ … }}.

    Результат последнего хода берём из сессии: так работает паттерн
    POST-Redirect-GET — после отправки формы браузер делает редирект на
    обычную страницу, и обновление (F5) не повторяет отправку.
    """
    # pop достаёт значение и сразу удаляет его: диалог с результатом
    # покажется один раз, после обновления страницы его уже не будет.
    result = request.session.pop("last_draw", None)

    drawn = None
    if request.user.is_authenticated:
        drawn = OmikujiDraw.objects.filter(
            user=request.user, day=services.today_in_garden()
        ).first()

    # today — настоящий листок на сегодня (влияет на герой-блок).
    today = (
        _result_payload(drawn.fortune, reward=drawn.reward, saved=True, slip="1")
        if drawn
        else None
    )

    return {
        "current_page": "home",
        # Настоящий листок на сегодня (только для сохранённых).
        "today": today,
        # Что показать в диалоге: свежий ход (в том числе пробный) или сегодняшний.
        "card": result or today,
        # Есть ли свежий результат: включает автопоказ диалога.
        "result": result,
    }


@require_GET
def home(request):
    """Главная страница: герой-блок и кнопка «Выбрать листок»."""
    return render(request, "garden/home.html", _home_context(request))


@require_POST
def draw(request):
    """Обрабатывает выбор листка.

    Гость и режим «пробный листок» получают предсказание без сохранения.
    Авторизованный игрок получает настоящий листок: удача начисляется,
    а повторный запрос в тот же день вернёт тот же результат.

    Результат кладём в сессию и делаем redirect на главную: страница
    обновляется обычным GET-ом, поэтому F5 не повторяет вытягивание.
    """
    form = DrawForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Не удалось открыть листок. Попробуй ещё раз.")
        return redirect("home")

    trial = bool(form.cleaned_data.get("trial"))
    # Номер листка приходит строкой «1»…«3»; пусто — считаем первым.
    slip = str(form.cleaned_data.get("slip") or "1")

    # Гость не может сохранить листок — для него это всегда демо-режим.
    if trial or not request.user.is_authenticated:
        code, _reward = services.trial_fortune()
        request.session["last_draw"] = _result_payload(
            constants.FORTUNES[code], reward=None, saved=False, slip=slip
        )
        return redirect("home")

    try:
        drawn = services.draw_today(request.user)
    except services.DomainError as error:
        messages.error(request, str(error))
        return redirect("home")

    request.session["last_draw"] = _result_payload(
        drawn.fortune, reward=drawn.reward, saved=True, slip=slip
    )
    return redirect("home")


@require_GET
def catalog(request):
    """Магазин талисманов: карточки с ценой и кнопкой покупки."""
    user = request.user
    offers = services.shop_offers(user if user.is_authenticated else None)
    return render(
        request,
        "garden/catalog.html",
        {
            "current_page": "catalog",
            "offers": offers,
            "discount": services.has_discount(user) if user.is_authenticated else False,
        },
    )


@require_POST
@login_required
def buy(request, code: str):
    """Покупка талисмана. После успеха — обратно в магазин с сообщением."""
    try:
        bought = services.buy_talisman(user=request.user, code=code)
    except services.DomainError as error:
        messages.error(request, str(error))
    else:
        if bought:
            messages.success(request, "Талисман куплен. Закрепи его в профиле.")
        else:
            messages.info(request, "Этот талисман уже есть в коллекции.")
    return redirect("catalog")


@require_GET
def ranking(request):
    """Рейтинг щедрости: подаренная удача и поддержка желаний."""
    return render(
        request,
        "garden/ranking.html",
        {
            "current_page": "ranking",
            "rows": services.generosity_ranking(),
        },
    )


@require_GET
def player(request, pk):
    """Публичный профиль игрока: имя и витрина талисманов."""
    player_obj = get_object_or_404(User, pk=pk)
    pins = services.pins_by_slot(player_obj)
    return render(
        request,
        "garden/player.html",
        {
            "current_page": "ranking",
            "player": player_obj,
            # Список слотов 1–3 в том же виде, что и в профиле: шаблону
            # удобнее перебирать список, чем искать ключ в словаре.
            "slots": [
                {"position": position, "talisman": pins.get(position)}
                for position in constants.PIN_SLOTS
            ],
        },
    )


def _pin_slots(user: User) -> list[dict]:
    """Готовит три слота витрины вместе с формой выбора талисмана.

    Каждый слот — отдельная форма: у неё своё скрытое поле slot, поэтому
    отправка одного селекта не задевает остальные.
    """
    pins = services.pins_by_slot(user)
    owned = list(Talisman.objects.filter(owners__user=user).order_by("price", "code"))
    slots = []
    for position in constants.PIN_SLOTS:
        talisman = pins.get(position)
        slots.append(
            {
                "position": position,
                "talisman": talisman,
                "form": PinForm(
                    owned=owned,
                    # Свой префикс id у каждой формы: иначе на странице
                    # три <select> с одинаковым id="id_talisman".
                    auto_id=f"id_slot{position}_%s",
                    initial={
                        "slot": position,
                        "talisman": talisman.pk if talisman else "",
                    },
                ),
            }
        )
    return slots


@require_GET
@login_required
def profile(request):
    """Личный кабинет: балансы, витрина, ссылки на разделы и выход."""
    return render(
        request,
        "garden/profile.html",
        {
            "current_page": "profile",
            "slots": _pin_slots(request.user),
            "owned": list(
                Talisman.objects.filter(owners__user=request.user).order_by("price", "code")
            ),
            "draws_total": OmikujiDraw.objects.filter(user=request.user).count(),
            "gifts_sent": Gift.objects.filter(sender=request.user).aggregate(
                total=Sum("amount")
            )["total"]
            or 0,
            "gifts_received": Gift.objects.filter(recipient=request.user).aggregate(
                total=Sum("amount")
            )["total"]
            or 0,
        },
    )


@require_POST
@login_required
def set_pin(request):
    """Ставит или снимает талисман в слоте витрины."""
    owned = list(Talisman.objects.filter(owners__user=request.user))
    form = PinForm(request.POST, owned=owned)
    if not form.is_valid():
        messages.error(request, "Не удалось обновить витрину.")
        return redirect("profile")

    try:
        services.set_profile_pin(
            user=request.user,
            slot=int(form.cleaned_data["slot"]),
            code=form.cleaned_data["talisman"] or None,
        )
    except services.DomainError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Витрина обновлена.")
    return redirect("profile")


@require_GET
@login_required
def mail(request):
    """Красные конверты: форма отправки, поиск игроков и входящие."""
    before = request.GET.get("before")
    cursor = int(before) if before and before.isdigit() else None

    letters = services.incoming_envelopes(request.user, before_id=cursor)
    term = (request.GET.get("term") or "").strip()

    # Получателя можно выбрать без JavaScript: ссылка «Выбрать» передаёт
    # его id в адресе, и форма открывается уже заполненной.
    initial = {}
    recipient_name = ""
    chosen = request.GET.get("recipient")
    if chosen:
        # Идентификатор приходит строкой из адреса — приводим к числу.
        chosen = chosen if chosen.isdigit() else None
    if chosen:
        recipient = (
            User.objects.filter(pk=int(chosen)).exclude(pk=request.user.pk).first()
        )
        if recipient is not None:
            initial["recipient"] = recipient.pk
            recipient_name = f"Кому — {recipient.display_name}"

    return render(
        request,
        "garden/mail.html",
        {
            "current_page": "mail",
            "letters": letters,
            # Если конвертов пришло ровно 25 — возможно, есть ещё: показываем кнопку.
            "has_more": len(letters) == constants.INBOX_PAGE_SIZE,
            "next_cursor": letters[-1].pk if letters else None,
            "send_form": SendEnvelopeForm(initial=initial),
            "recipient_name": recipient_name,
            "search_form": SearchForm(initial={"term": term}),
            "matches": services.find_players(term, viewer=request.user) if term else [],
            "term": term,
        },
    )


@require_GET
@login_required
def search_players(request):
    """JSON-поиск игроков для живого подбора получателя без перезагрузки."""
    term = (request.GET.get("term") or "").strip()
    results = [
        # id — целое число, его подставляет mail.js в скрытое поле формы.
        {"id": player.pk, "nickname": player.display_name}
        for player in services.find_players(term, viewer=request.user)
    ]
    return JsonResponse({"results": results})


@require_POST
@login_required
def send_envelope(request):
    """Отправка конверта: проверка формы, вызов сервиса, сообщение игроку."""
    form = SendEnvelopeForm(request.POST)
    if not form.is_valid():
        # Форма не прошла проверку — показываем первую ошибку человеку.
        first_error = next(iter(form.errors.values()))[0]
        messages.error(request, first_error)
        return redirect("mail")

    try:
        gift = services.send_envelope(
            sender=request.user,
            recipient_id=form.cleaned_data["recipient"],
            amount=form.cleaned_data["amount"],
            note=form.cleaned_data["note"],
            request_id=form.cleaned_data.get("request_id") or uuid.uuid4(),
        )
    except services.DomainError as error:
        messages.error(request, str(error))
    else:
        messages.success(
            request,
            f"Конверт доставлен: {gift.recipient.display_name} получил(а) "
            f"+{gift.amount} удачи.",
        )
    return redirect("mail")


def donate(request):
    """Демо-оплата монет.

    GET — показать форму, POST — провести «платёж» и вернуть в профиль.
    Одна view на оба метода: так форма и её обработка живут рядом.
    """
    if not request.user.is_authenticated:
        return redirect(f"{reverse('login')}?next={reverse('donate')}")

    form = TopUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        coins = form.cleaned_data["package"]
        try:
            created = services.demo_top_up(
                user=request.user,
                coins=coins,
                request_id=form.cleaned_data.get("request_id") or uuid.uuid4(),
            )
        except services.DomainError as error:
            messages.error(request, str(error))
        else:
            if created:
                messages.success(request, f"Оплачено · +{coins} монет.")
            else:
                messages.info(request, "Этот платёж уже был зачислен ранее.")
            return redirect("profile")

    return render(
        request,
        "garden/donate.html",
        {
            "current_page": "donate",
            "form": form,
        },
    )


def wishes(request):
    """Стена желаний: список открытых желаний и форма нового.

    Страница открыта всем — гостю интересно посмотреть, о чём мечтают
    игроки. Действия (создать желание, поддержать) требуют входа:
    создание проверяется ниже, поддержка защищена @login_required.
    """
    if request.method == "POST" and not request.user.is_authenticated:
        return redirect(f"{reverse('login')}?next={reverse('wishes')}")

    form = WishForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            services.create_wish(author=request.user, body=form.cleaned_data["body"])
        except services.DomainError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Желание добавлено.")
            return redirect("wishes")

    rows = services.wishes_with_totals(only_open=True)
    # К каждой карточке прикладываем свою форму поддержки: у неё отдельный
    # токен request_id, поэтому повторная отправка не спишет удачу дважды.
    cards = [
        {**row, "form": SupportWishForm(auto_id=f"id_wish{row['wish'].pk}_%s")}
        for row in rows
    ]
    return render(
        request,
        "garden/wishes.html",
        {
            "current_page": "wishes",
            "rows": cards,
            "form": form,
            # Шаблон показывает формы только вошедшему игроку.
            "can_act": request.user.is_authenticated,
        },
    )


@require_POST
@login_required
def support_wish(request, pk: int):
    """Поддержка чужого желания удачей."""
    form = SupportWishForm(request.POST)
    if not form.is_valid():
        first_error = next(iter(form.errors.values()))[0]
        messages.error(request, first_error)
        return redirect("wishes")

    try:
        services.support_wish(
            supporter=request.user,
            wish_id=pk,
            amount=form.cleaned_data["amount"],
            note=form.cleaned_data["note"],
            request_id=form.cleaned_data.get("request_id") or uuid.uuid4(),
        )
    except services.DomainError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Спасибо! Удача ушла автору желания.")
    return redirect("wishes")


class RegisterView(FormView):
    """Регистрация нового игрока.

    FormView — стандартная «заготовка» Django для страницы с формой:
    она сама рисует форму на GET, проверяет её на POST и вызывает form_valid,
    если ошибок нет. Нам остаётся только описать, что делать после успеха.
    """

    template_name = "registration/register.html"
    form_class = RegisterForm
    success_url = reverse_lazy("home")

    def dispatch(self, request, *args, **kwargs):
        """Уже вошедшему регистрация не нужна — ведём в профиль."""
        if request.user.is_authenticated:
            return redirect("profile")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        """Создаёт игрока, сразу входит под ним и ведёт на главную."""
        user = form.save()
        login(self.request, user)
        messages.success(
            self.request, f"Добро пожаловать в сад, {user.display_name}!"
        )
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        """Добавляет в контекст текущую страницу (для подсветки меню)."""
        context = super().get_context_data(**kwargs)
        context["current_page"] = "register"
        return context


def handler404(request, exception=None):
    """Своя страница 404: шаблон 404.html в корне шаблонов."""
    return render(request, "404.html", status=404)


def handler500(request):
    """Своя страница 500."""
    return render(request, "500.html", status=500)

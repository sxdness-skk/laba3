"""View-функции приложения — слой C (контроллер) в архитектуре MVC.

Каждая функция получает HttpRequest и возвращает HttpResponse (обычно
отрендеренный шаблон). Работа view устроена одинаково:

    1. собрать данные через services/модели;
    2. если пришёл POST — проверить форму и вызвать сервис;
    3. положить результат в контекст и отдать шаблон.

Никакой игровой логики здесь нет: правила живут в services.py. View знает
только про HTTP — коды ответов, редиректы, сообщения пользователю и формат
ответа (HTML или JSON для запросов из JavaScript).
"""
from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from . import constants, services
from .forms import (
    DrawForm,
    LoginForm,
    PinForm,
    RegisterForm,
    SearchForm,
    SendEnvelopeForm,
    TopUpForm,
)
from .models import OmikujiDraw, Talisman, User


def _card_payload(fortune, *, reward, saved: bool, slip: str) -> dict:
    """Собирает данные листка для шаблона и для ответа JSON.

    Один формат используют серверный рендер и JavaScript: и «сегодняшний»
    листок, и только что вытянутый выглядят одинаково.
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


def _wants_json(request) -> bool:
    """Проверяет, что ответ ждёт скрипт, а не браузер целиком.

    app.js отправляет fetch с заголовком X-Requested-With; обычная отправка
    формы такого заголовка не несёт. Так один и тот же view обслуживает
    и «живое» вытягивание листка, и работу без JavaScript.
    """
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _home_context(request, *, result: dict | None = None) -> dict:
    """Контекст главной: листок на сегодня и (после POST) свежий результат."""
    drawn = None
    if request.user.is_authenticated:
        drawn = OmikujiDraw.objects.filter(
            user=request.user, day=services.today_in_garden()
        ).first()

    return {
        "current_page": "home",
        # card — что показать в диалоге: сегодняшний листок или свежий ход.
        "card": (
            _card_payload(drawn.fortune, reward=drawn.reward, saved=True, slip="1")
            if drawn
            else None
        ),
        # result — только после обычной (не AJAX) отправки формы.
        "result": result,
    }


@require_GET
def home(request):
    """Главная страница: герой-блок и диалог с листками.

    Результат, сохранённый предыдущим POST, забираем из сессии: так работает
    паттерн POST-Redirect-GET и обновление страницы не повторяет действие.
    """
    result = request.session.pop("last_draw", None)
    return render(request, "garden/home.html", _home_context(request, result=result))


@require_POST
def draw(request):
    """Выдаёт листок: настоящий — игроку, пробный — гостю.

    Скрипт получает JSON и рисует результат без перезагрузки (как в исходной
    версии сайта). Без JavaScript тот же POST приводит к редиректу, а текст
    листка показывает блок <noscript>.
    """
    form = DrawForm(request.POST)
    if not form.is_valid():
        if _wants_json(request):
            return JsonResponse(
                {"error": "Не удалось открыть листок. Попробуй ещё раз."}, status=400
            )
        messages.error(request, "Не удалось открыть листок. Попробуй ещё раз.")
        return redirect("home")

    trial = bool(form.cleaned_data.get("trial"))
    # Номер листка приходит строкой «1»…«3»; пусто — считаем первым.
    slip = str(form.cleaned_data.get("slip") or "1")

    # Гость не может сохранить листок — для него это всегда демо-режим.
    if trial or not request.user.is_authenticated:
        code, _reward = services.random_fortune()
        payload = _card_payload(
            constants.FORTUNES[code], reward=None, saved=False, slip=slip
        )
        if _wants_json(request):
            return JsonResponse(payload)
        request.session["last_draw"] = payload
        return redirect("home")

    try:
        drawn = services.draw_today(request.user)
    except services.DomainError as error:
        if _wants_json(request):
            return JsonResponse({"error": str(error)}, status=400)
        messages.error(request, str(error))
        return redirect("home")

    payload = _card_payload(drawn.fortune, reward=drawn.reward, saved=True, slip=slip)
    if _wants_json(request):
        return JsonResponse(payload)
    request.session["last_draw"] = payload
    return redirect("home")


@require_GET
def catalog(request):
    """Магазин талисманов: карточки с ценой и кнопкой покупки."""
    user = request.user
    return render(
        request,
        "garden/catalog.html",
        {
            "current_page": "catalog",
            "offers": services.shop_offers(user if user.is_authenticated else None),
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
    """Рейтинг щедрости: подаренная удача."""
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
            # Список слотов 1–3: шаблону удобнее перебирать список, чем
            # искать ключ в словаре.
            "slots": [
                {"position": position, "talisman": pins.get(position)}
                for position in constants.PIN_SLOTS
            ],
        },
    )


def _pin_slots(user: User) -> list[dict]:
    """Готовит три слота витрины вместе с формой выбора талисмана.

    Каждый слот — отдельная форма: у неё своё скрытое поле slot, поэтому
    отправка одного селекта не задевает остальные. auto_id делает id полей
    уникальными на странице.
    """
    pins = services.pins_by_slot(user)
    owned = list(Talisman.objects.filter(owners__user=user).order_by("price", "code"))
    return [
        {
            "position": position,
            "talisman": pins.get(position),
            "form": PinForm(
                owned=owned,
                auto_id=f"id_slot{position}_%s",
                initial={
                    "slot": position,
                    "talisman": pins[position].pk if position in pins else "",
                },
            ),
        }
        for position in constants.PIN_SLOTS
    ]


def _redirect_target(request) -> str | None:
    """Возвращает безопасный адрес из параметра next (или None).

    Проверка url_has_allowed_host_and_scheme не даёт увести игрока на чужой
    сайт через ?next=https://evil.example — это открытый редирект.
    """
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None


def _auth_page(request):
    """Форма входа/регистрации прямо на странице профиля.

    Так же было в исходном сайте: гость видел в разделе «Профиль» форму
    входа с кнопкой-переключателем «Зарегистрироваться», а не отдельную
    страницу.
    """
    mode = request.POST.get("mode") or request.GET.get("mode") or "login"

    if request.method == "POST":
        if mode == "register":
            form = RegisterForm(request.POST)
            if form.is_valid():
                user = form.save()
                login(request, user)
                return redirect(_redirect_target(request) or "profile")
        else:
            form = LoginForm(request, data=request.POST)
            if form.is_valid():
                login(request, form.get_user())
                return redirect(_redirect_target(request) or "profile")
    else:
        form = RegisterForm() if mode == "register" else LoginForm()

    return render(
        request,
        "garden/auth.html",
        {
            "current_page": "profile",
            "auth_form": form,
            "mode": mode,
            "next": request.POST.get("next") or request.GET.get("next") or "",
        },
    )


def profile(request):
    """Личный кабинет или форма входа для гостя — один адрес /profile/."""
    if not request.user.is_authenticated:
        return _auth_page(request)

    return render(
        request,
        "garden/profile.html",
        {
            "current_page": "profile",
            "slots": _pin_slots(request.user),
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
    return redirect("profile")


@require_POST
def logout_user(request):
    """Выход: только POST, чтобы выход нельзя было вызвать ссылкой."""
    logout(request)
    return redirect("home")


def mail(request):
    """Красные конверты: поиск получателя и входящие.

    Гостю показываем приглашение войти (как в исходной версии), а не
    редирект на страницу входа.
    """
    if not request.user.is_authenticated:
        return render(
            request, "garden/mail.html", {"current_page": "mail", "gate": True}
        )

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
            "gate": False,
            "letters": letters,
            # Если конвертов пришло ровно 25 — возможно, есть ещё.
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
    """JSON-поиск игроков для живого подбора получателя."""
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
    """Демо-оплата монет: гостю — приглашение, игроку — форма и платёж."""
    if not request.user.is_authenticated:
        return render(
            request, "garden/donate.html", {"current_page": "donate", "gate": True}
        )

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
        {"current_page": "donate", "gate": False, "form": form},
    )

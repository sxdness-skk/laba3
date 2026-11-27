"""Маршруты приложения garden.

Список URL → view. Параметр name нужен, чтобы в шаблонах и коде писать
{% url 'profile' %} вместо жёсткой строки «/profile/»: при смене адреса
ссылки пересчитываются сами.

Формат строки: path("адрес/", view, name="имя").
Угловые скобки задают переменную прямо в адресе:
    <slug:code> — строка-идентификатор талисмана («cat», «frog»),
    <int:pk>    — числовой идентификатор игрока,
    <int:pk>    — числовой идентификатор желания.
"""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    # --- Главная и омикудзи -------------------------------------------------
    path("", views.home, name="home"),
    path("draw/", views.draw, name="draw"),
    # --- Магазин талисманов -------------------------------------------------
    path("catalog/", views.catalog, name="catalog"),
    path("catalog/<slug:code>/buy/", views.buy, name="buy"),
    # --- Рейтинг и публичные профили ---------------------------------------
    path("ranking/", views.ranking, name="ranking"),
    path("player/<int:pk>/", views.player, name="player"),
    # --- Личный кабинет -----------------------------------------------------
    path("profile/", views.profile, name="profile"),
    path("profile/pin/", views.set_pin, name="set_pin"),
    # --- Красные конверты ---------------------------------------------------
    path("mail/", views.mail, name="mail"),
    path("mail/search/", views.search_players, name="search_players"),
    path("mail/send/", views.send_envelope, name="send_envelope"),
    # --- Демо-оплата и желания ---------------------------------------------
    path("donate/", views.donate, name="donate"),
    path("wishes/", views.wishes, name="wishes"),
    path("wishes/<int:pk>/support/", views.support_wish, name="support_wish"),
    # --- Авторизация --------------------------------------------------------
    # Стандартные view Django: сами рисуют форму, проверяют пароль,
    # пишут сессию и делают редирект.
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("accounts/register/", views.RegisterView.as_view(), name="register"),
]

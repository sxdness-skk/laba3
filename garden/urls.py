"""Маршруты приложения garden.

Список URL → view. Параметр name нужен, чтобы в шаблонах и коде писать
{% url 'profile' %} вместо жёсткой строки «/profile/»: при смене адреса
ссылки пересчитываются сами.

Угловые скобки задают переменную прямо в адресе:
    <slug:code> — код талисмана («cat», «frog»),
    <int:pk>    — числовой идентификатор игрока.

Набор адресов повторяет разделы исходного сайта: главная, талисманы,
рейтинг, профиль участника, личный кабинет, конверты, монеты.
"""
from django.urls import path

from . import views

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
    # --- Личный кабинет: профиль, вход, витрина, выход ----------------------
    path("profile/", views.profile, name="profile"),
    path("profile/pin/", views.set_pin, name="set_pin"),
    path("profile/logout/", views.logout_user, name="logout"),
    # --- Красные конверты ---------------------------------------------------
    path("mail/", views.mail, name="mail"),
    path("mail/search/", views.search_players, name="search_players"),
    path("mail/send/", views.send_envelope, name="send_envelope"),
    # --- Демо-оплата --------------------------------------------------------
    path("donate/", views.donate, name="donate"),
]

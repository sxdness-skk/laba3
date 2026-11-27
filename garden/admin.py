"""Настройка админки Django — служебная панель управления данными.

Админка не является частью «игры», но она бесплатно даёт удобный интерфейс
для всех моделей: список игроков, правка балансов, каталог, конверты.
Регистрация модели одной строкой уже создаёт страницы списка и формы.

Доступ: http://127.0.0.1:8000/admin/ — нужен пользователь с is_staff=True
(создаётся командой `python manage.py createsuperuser`).
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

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
from .forms import RegisterForm

# Заголовки админки.
admin.site.site_header = "Сад удачи · админка"
admin.site.site_title = "Сад удачи"
admin.site.index_title = "Управление садом"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Игроки: balances и игровые поля рядом со стандартными правами."""

    # RegisterForm подходит на роль формы добавления: в нём есть почта,
    # имя и два поля пароля, а сохранение создаёт корректного пользователя.
    add_form = RegisterForm
    ordering = ("display_name",)
    list_display = ("display_name", "email", "luck_balance", "coin_balance", "is_staff")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("display_name", "email")

    # Порядок и группировка полей на странице редактирования.
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Профиль", {"fields": ("display_name", "luck_balance", "coin_balance")}),
        ("Права", {
            "fields": ("is_active", "is_staff", "is_superuser",
                       "groups", "user_permissions")
        }),
        ("Даты", {"fields": ("last_login", "date_joined")}),
    )
    # Поля на странице «добавить пользователя».
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "display_name", "password1", "password2"),
        }),
    )


@admin.register(Talisman)
class TalismanAdmin(admin.ModelAdmin):
    """Каталог талисманов: цена, редкость, тексты карточки."""

    list_display = ("code", "name", "rarity", "price")
    list_filter = ("rarity",)
    search_fields = ("code", "name")
    ordering = ("price", "code")


@admin.register(UserTalisman)
class UserTalismanAdmin(admin.ModelAdmin):
    """Купленные талисманы (история покупок)."""

    list_display = ("user", "talisman", "purchased_at")
    list_filter = ("talisman",)
    search_fields = ("user__display_name", "user__email")
    autocomplete_fields = ("user",)


@admin.register(ProfilePin)
class ProfilePinAdmin(admin.ModelAdmin):
    """Витрина профиля: какой талисман в каком слоте."""

    list_display = ("user", "slot", "talisman")
    list_filter = ("slot", "talisman")
    search_fields = ("user__display_name",)


@admin.register(OmikujiDraw)
class OmikujiDrawAdmin(admin.ModelAdmin):
    """Вытянутые листки: удобно смотреть статистику исходов."""

    list_display = ("user", "day", "outcome", "reward", "created_at")
    list_filter = ("outcome", "day")
    search_fields = ("user__display_name",)
    date_hierarchy = "day"


@admin.register(Gift)
class GiftAdmin(admin.ModelAdmin):
    """Конверты: кто сколько подарил и когда."""

    list_display = ("sender", "recipient", "amount", "created_at")
    list_filter = ("created_at",)
    search_fields = ("sender__display_name", "recipient__display_name")
    autocomplete_fields = ("sender", "recipient")
    # Токен запроса — служебное поле, в списке он не нужен.
    exclude = ("request_id",)


@admin.register(Wish)
class WishAdmin(admin.ModelAdmin):
    """Желания игроков."""

    list_display = ("author", "body", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("author__display_name", "body")


@admin.register(WishSupport)
class WishSupportAdmin(admin.ModelAdmin):
    """Поддержка желаний."""

    list_display = ("wish", "supporter", "amount", "created_at")
    search_fields = ("supporter__display_name", "wish__body")
    exclude = ("request_id",)


@admin.register(DemoPayment)
class DemoPaymentAdmin(admin.ModelAdmin):
    """Демо-платежи за монеты."""

    list_display = ("user", "package", "created_at")
    list_filter = ("package",)
    search_fields = ("user__display_name",)
    exclude = ("request_id",)

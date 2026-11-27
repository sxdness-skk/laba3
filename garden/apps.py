"""Конфигурация приложения garden.

Django подключает приложения через этот класс (см. INSTALLED_APPS =
"garden"), а не через модуль целиком. Здесь же можно описать человеческое
название для админки и код, который выполняется при старте.
"""
from django.apps import AppConfig


class GardenConfig(AppConfig):
    """Приложение «Сад удачи»: омикудзи, талисманы, конверты, рейтинг."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "garden"
    verbose_name = "Сад удачи"

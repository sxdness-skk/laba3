"""Точка входа WSGI — интерфейс между веб-сервером и Django-приложением.

Используется боевыми серверами (gunicorn, uWSGI, IIS) для запуска сайта.
Для локальной работы достаточно manage.py runserver.
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "laba3.settings")

application = get_wsgi_application()

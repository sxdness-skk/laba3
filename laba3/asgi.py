"""Точка входа ASGI — асинхронный аналог wsgi.py.

Нужен, если сайт запускают через ASGI-сервер (uvicorn, daphne).
Синхронный код проекта работает и через него.
"""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "laba3.settings")

application = get_asgi_application()

#!/usr/bin/env python
"""Утилита командной строки Django для проекта «Сад удачи».

Через этот файл запускаются все служебные команды:

    python manage.py runserver      — локальный сервер разработки
    python manage.py migrate        — применить миграции (создать таблицы)
    python manage.py createsuperuser— создать администратора
    python manage.py test           — запустить автотесты

Строка `os.environ.setdefault(...)` подставляет модуль настроек по умолчанию:
все команды из этого файла будут читать laba3/settings.py.
"""
import os
import sys


def main() -> None:
    """Точка входа: сообщаем Django, где лежат настройки, и отдаём ему argv."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "laba3.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:  # pragma: no cover - защита от кривой установки
        raise ImportError(
            "Не удалось импортировать Django. Убедитесь, что зависимости "
            "установлены: pip install -r requirements.txt"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()

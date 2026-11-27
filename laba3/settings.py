"""Настройки Django-проекта «Сад удачи».

Файл читается Django при каждом запуске. Здесь собраны все «глобальные»
решения проекта: список приложений, база данных, шаблоны, статика,
часовой пояс и правила входа.

Значения, которые не должны попадать в репозиторий (секретный ключ, режим
отладки, список хостов), берутся из переменных окружения с безопасными
значениями по умолчанию для локальной разработки.
"""
from pathlib import Path
import os

# BASE_DIR — корень проекта: папка, в которой лежат manage.py и каталоги
# templates/, static/. Все остальные пути строятся относительно него,
# поэтому проект можно перенести в другую папку без правки настроек.
BASE_DIR = Path(__file__).resolve().parent.parent

# Секретный ключ нужен для подписи cookie и токенов форм (CSRF).
# В продакшене его задают переменной окружения DJANGO_SECRET_KEY.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-insecure-key-change-me-before-deploy-0123456789",
)

# DEBUG=True включает подробные страницы ошибок и раздачу статики Django.
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

# Список доменов, на которых разрешено обслуживать запросы.
# В режиме отладки пускаем всё, иначе — только явно перечисленные хосты.
ALLOWED_HOSTS = (
    ["*"]
    if DEBUG
    else [host for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",") if host]
)

# Приложения, из которых собирается сайт.
# Первые шесть — стандартные приложения Django (админка, авторизация,
# сессии, сообщения, статика), последнее — наше собственное приложение.
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "garden",
]

# Промежуточные слои: каждый запрос проходит их сверху вниз, ответ — снизу вверх.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Главный файл маршрутов проекта.
ROOT_URLCONF = "laba3.urls"

# Настройки шаблонов (в терминах MVC — это слой View).
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Общая папка шаблонов проекта.
        "DIRS": [BASE_DIR / "templates"],
        # Разрешает искать шаблоны ещё и внутри приложений (templates/ в app).
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                # Подмешивают в каждый шаблон request, user, messages, csrf_token.
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# Точки входа для серверов WSGI/ASGI.
WSGI_APPLICATION = "laba3.wsgi.application"
ASGI_APPLICATION = "laba3.asgi.application"

# База данных. SQLite — файл рядом с manage.py, ничего устанавливать не нужно.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Проверки пароля при регистрации и смене пароля.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 6}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Язык интерфейса и формат дат/чисел.
LANGUAGE_CODE = "ru-ru"

# Часовой пояс сайта. По нему считается «сегодня» для омикудзи:
# новый листок выдаётся в 00:00 по Владивостоку.
TIME_ZONE = "Asia/Vladivostok"
USE_I18N = True
USE_TZ = True  # даты хранятся в UTC, показываются в TIME_ZONE

# Статика: CSS, JS, шрифты, картинки.
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # сюда collectstatic собирает файлы для продакшена

# Тип первичных ключей по умолчанию для новых моделей.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Своя модель пользователя: у неё есть имя, удача и монеты.
AUTH_USER_MODEL = "garden.User"

# Куда отправлять гостя, которому нужен вход, и куда возвращать после входа.
# Вход и регистрация живут на странице профиля — как в исходном сайте,
# поэтому отдельного адреса /login/ нет.
LOGIN_URL = "profile"
LOGIN_REDIRECT_URL = "profile"

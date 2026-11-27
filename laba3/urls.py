"""Корневые маршруты проекта.

Django сверяет адрес запроса с этим списком и передаёт управление
нужному view. Здесь только две «ветки»: админка и всё, что относится
к приложению garden (остальные маршруты описаны в garden/urls.py).
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    # /admin/ — стандартная админка Django для управления данными.
    path("admin/", admin.site.urls),
    # Всё остальное — в приложении garden. Пустой префикс означает,
    # что адреса из garden/urls.py доступны от корня сайта.
    path("", include("garden.urls")),
]

# В режиме отладки Django сам раздаёт файлы статики (в продакшене это
# делает веб-сервер после команды collectstatic).
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

# Свои страницы ошибок: шаблоны 404.html и 500.html в корне папки templates.
handler404 = "garden.views.handler404"
handler500 = "garden.views.handler500"

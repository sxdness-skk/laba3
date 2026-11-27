"""Команда `python manage.py seed_catalog`.

Заполняет справочник талисманов данными из garden/constants.py.
Команда идемпотентна: повторный запуск не создаёт дубликатов, а обновляет
названия, цены и тексты — удобно, если каталог правили в constants.py.

Примеры:
    python manage.py seed_catalog          # создать/обновить каталог
    python manage.py seed_catalog --reset  # сначала удалить все талисманы
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from garden import constants
from garden.models import Talisman


class Command(BaseCommand):
    """Создаёт или обновляет шесть талисманов каталога."""

    help = "Заполняет каталог талисманов данными из garden/constants.py"

    def add_arguments(self, parser):
        """Описание флагов команды (появятся в --help)."""
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Удалить существующие талисманы перед заполнением",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """Основная логика: пройти по каталогу и синхронизировать базу."""
        if options["reset"]:
            deleted, _ = Talisman.objects.all().delete()
            self.stdout.write(f"Удалено записей: {deleted}")

        created_count = 0
        updated_count = 0

        for seed in constants.TALISMANS:
            # update_or_create: найти по code, при отсутствии — создать,
            # при наличии — обновить перечисленные поля.
            _, created = Talisman.objects.update_or_create(
                code=seed.code,
                defaults={
                    "glyph": seed.glyph,
                    "name": seed.name,
                    "rarity": seed.rarity,
                    "price": seed.price,
                    "description": seed.description,
                    "effect": seed.effect,
                    "image": seed.image,
                },
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Каталог готов: создано {created_count}, обновлено {updated_count}."
            )
        )

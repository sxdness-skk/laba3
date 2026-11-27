"""Убираем таблицы желаний.

В исходной схеме Supabase таблицы wishes и wish_supports были, но
интерфейса к ним не существовало: игрок не мог ни загадать желание,
ни поддержать чужое. В Django-версии эти таблицы не нужны — рейтинг
щедрости считает только подаренные конверты, как и было на сайте.

Миграция удаляет обе таблицы в правильном порядке: сначала поддержки
(у них внешний ключ на желание), потом сами желания.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("garden", "0002_seed_catalog"),
    ]

    operations = [
        migrations.DeleteModel(name="WishSupport"),
        migrations.DeleteModel(name="Wish"),
    ]

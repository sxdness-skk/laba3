"""Модели приложения «Сад удачи» — слой M в архитектуре MVC.

Каждый класс описывает одну таблицу базы данных. Django сам создаёт SQL
по этому описанию (команды makemigrations/migrate), поэтому в коде проекта
нет ни одной строки ручного SQL.

Набор таблиц повторяет исходную схему Supabase: игрок, листки омикудзи,
конверты, талисманы, купленные талисманы, витрина профиля и демо-платежи.
Таблицы желаний (wishes / wish_supports) из исходника не переносим: в
интерфейсе сайта их никогда не было, а рейтинг считался по подаркам.

Связи:

    User ──< OmikujiDraw          (по одному листку в день)
    User ──< UserTalisman >── Talisman   (купленные талисманы)
    User ──< ProfilePin   >── Talisman   (три слота витрины)
    User ──< Gift >── User               (отправленные и полученные конверты)
    User ──< DemoPayment                 (демо-платежи за монеты)
"""
import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from . import constants


class UserManager(BaseUserManager):
    """Менеджер пользователей: вход по почте вместо логина.

    Django по умолчанию ищет пользователя по полю `username`. Мы убрали
    это поле (см. класс User) и сказали Django, что идентификатор входа —
    `email`, поэтому создание пользователя тоже нужно переопределить.
    """

    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra):
        """Создаёт обычного игрока: нормализует почту и хеширует пароль."""
        if not email:
            raise ValueError("Нужно указать почту")
        # lower() нужен, чтобы Ivan@Mail.ru и ivan@mail.ru не стали двумя аккаунтами.
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        # set_password не хранит пароль открытым — только его хеш.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra):
        """Создаёт администратора (используется командой createsuperuser)."""
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("is_active", True)
        if extra.get("is_staff") is not True:
            raise ValueError("Администратор должен иметь is_staff=True")
        if extra.get("is_superuser") is not True:
            raise ValueError("Администратор должен иметь is_superuser=True")
        return self.create_user(email, password, **extra)


class User(AbstractUser):
    """Игрок «Сада удачи».

    Наследуемся от AbstractUser: пароль, права и флаги уже реализованы
    Django. Добавляем игровые поля и убираем `username`, потому что вход
    в исходном сайте был по почте.
    """

    # username = None убирает стандартное поле логина из модели и из формы.
    username = None
    email = models.EmailField("почта", unique=True)
    display_name = models.CharField(
        "имя", max_length=constants.MAX_NAME, default="Путник"
    )
    # Балансы не могут быть отрицательными: Positive-поле плюс проверка в базе.
    luck_balance = models.PositiveBigIntegerField("удача", default=0)
    coin_balance = models.PositiveBigIntegerField("монеты", default=0)

    # Какое поле используется как логин и какие поля спрашивать при создании.
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]

    objects = UserManager()

    class Meta:
        verbose_name = "игрок"
        verbose_name_plural = "игроки"
        ordering = ("display_name", "id")

    def __str__(self) -> str:
        """Строковое представление — имя в списках админки и в отладке."""
        return f"{self.display_name} <{self.email}>"


class Talisman(models.Model):
    """Талисман из каталога магазина (справочник товаров)."""

    # code — короткий ключ ('cat', 'frog'…), он же первичный ключ.
    code = models.SlugField("код", max_length=32, primary_key=True)
    glyph = models.CharField("иероглиф", max_length=4, default="守")
    name = models.CharField("название", max_length=64)
    description = models.TextField("описание")
    effect = models.TextField("эффект")
    rarity = models.CharField("редкость", max_length=32, default="Обычный")
    price = models.PositiveIntegerField(
        "цена", validators=[MinValueValidator(1)], default=50
    )
    image = models.CharField("файл картинки", max_length=64, default="cat.png")

    class Meta:
        verbose_name = "талисман"
        verbose_name_plural = "талисманы"
        ordering = ("price", "code")

    def __str__(self) -> str:
        return self.name


class UserTalisman(models.Model):
    """Факт покупки: у игрока есть такой-то талисман."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="owned_talismans",
        verbose_name="игрок",
    )
    talisman = models.ForeignKey(
        Talisman, on_delete=models.CASCADE, related_name="owners",
        verbose_name="талисман",
    )
    purchased_at = models.DateTimeField("куплен", auto_now_add=True)

    class Meta:
        verbose_name = "купленный талисман"
        verbose_name_plural = "купленные талисманы"
        # Один и тот же талисман нельзя купить дважды.
        constraints = [
            models.UniqueConstraint(
                fields=("user", "talisman"), name="unique_user_talisman"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.display_name} — {self.talisman.name}"


class ProfilePin(models.Model):
    """Закреплённый талисман на витрине профиля (три слота)."""

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="pins", verbose_name="игрок"
    )
    slot = models.PositiveSmallIntegerField(
        "слот", validators=[MinValueValidator(1), MaxValueValidator(3)]
    )
    talisman = models.ForeignKey(
        Talisman, on_delete=models.CASCADE, related_name="pins",
        verbose_name="талисман",
    )

    class Meta:
        verbose_name = "закреплённый талисман"
        verbose_name_plural = "витрина профиля"
        constraints = [
            # В одном слоте — один талисман…
            models.UniqueConstraint(fields=("user", "slot"), name="unique_pin_slot"),
            # …и один талисман нельзя закрепить в двух слотах сразу.
            models.UniqueConstraint(
                fields=("user", "talisman"), name="unique_pin_talisman"
            ),
            models.CheckConstraint(
                condition=Q(slot__gte=1, slot__lte=3), name="pin_slot_between_1_and_3"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user.display_name} · слот {self.slot}: {self.talisman.name}"


class OmikujiDraw(models.Model):
    """Вытянутый листок омикудзи: одна запись на игрока в календарный день."""

    class Outcome(models.TextChoices):
        """Варианты исхода. Тексты совпадают с constants.FORTUNES."""

        GREAT = "great", "Большая удача"
        GOOD = "good", "Хорошая удача"
        SMALL = "small", "Малая удача"
        POOR = "poor", "Плохая удача"

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="draws", verbose_name="игрок"
    )
    day = models.DateField("день")
    outcome = models.CharField("исход", max_length=8, choices=Outcome.choices)
    reward = models.PositiveSmallIntegerField("награда")
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "листок омикудзи"
        verbose_name_plural = "листки омикудзи"
        ordering = ("-day", "-id")
        # Главное правило игры: один листок в день. Гарантируется базой,
        # а не только проверкой в коде — гонка двух запросов невозможна.
        constraints = [
            models.UniqueConstraint(fields=("user", "day"), name="one_draw_per_day")
        ]

    def __str__(self) -> str:
        return f"{self.user.display_name} · {self.day} · {self.get_outcome_display()}"

    @property
    def fortune(self):
        """Возвращает объект Fortune (иероглиф, заголовок, совет) для шаблона."""
        return constants.FORTUNES.get(self.outcome)


class Gift(models.Model):
    """Красный конверт: перевод удачи от игрока к игроку."""

    sender = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="sent_gifts",
        verbose_name="отправитель",
    )
    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="received_gifts",
        verbose_name="получатель",
    )
    amount = models.PositiveIntegerField(
        "сколько удачи", validators=[MinValueValidator(1)]
    )
    note = models.CharField("записка", max_length=constants.MAX_NOTE, blank=True,
                            default="")
    # request_id — ключ идемпотентности: браузер присылает один и тот же
    # токен при повторной отправке, и второй конверт не создаётся.
    request_id = models.UUIDField("токен запроса", default=uuid.uuid4)
    created_at = models.DateTimeField("отправлен", auto_now_add=True)

    class Meta:
        verbose_name = "конверт"
        verbose_name_plural = "конверты"
        ordering = ("-id",)
        indexes = [
            # Ускоряет «входящие»: выборка по получателю с сортировкой по id.
            models.Index(fields=("recipient", "-id"), name="gift_inbox_idx"),
        ]
        constraints = [
            # Себе отправлять нельзя — проверка на уровне базы.
            models.CheckConstraint(
                condition=~Q(sender=F("recipient")), name="gift_not_to_self"
            ),
            # Повтор с тем же токеном от того же отправителя — та же операция.
            models.UniqueConstraint(
                fields=("sender", "request_id"), name="unique_gift_request"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sender.display_name} → {self.recipient.display_name}: +{self.amount}"


class DemoPayment(models.Model):
    """Демо-платёж: пополнение монет через ненастоящую карту.

    Таблица нужна ради идемпотентности: один токен запроса = одно
    пополнение, даже если пользователь нажал кнопку дважды.
    """

    class Package(models.IntegerChoices):
        SMALL = 100, "100 монет"
        MEDIUM = 500, "500 монет"
        LARGE = 1000, "1000 монет"

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="payments", verbose_name="игрок"
    )
    package = models.PositiveIntegerField("пакет", choices=Package.choices)
    request_id = models.UUIDField("токен запроса", default=uuid.uuid4)
    created_at = models.DateTimeField("проведён", auto_now_add=True)

    class Meta:
        verbose_name = "демо-платёж"
        verbose_name_plural = "демо-платежи"
        ordering = ("-id",)
        constraints = [
            models.UniqueConstraint(
                fields=("user", "request_id"), name="unique_payment_request"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.display_name}: +{self.package}"

from django.conf import settings
from django.db import models
from django.utils import timezone


class Lock(models.Model):
    name = models.CharField(max_length=150)
    device_id = models.CharField(max_length=100, unique=True)
    location = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    last_activity = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.device_id})"


class NFCCard(models.Model):
    uid = models.CharField(max_length=32, unique=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="nfc_cards",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)
    comment = models.TextField(blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uid"]

    def __str__(self):
        return self.uid


class AccessPermission(models.Model):
    card = models.ForeignKey(
        NFCCard,
        on_delete=models.CASCADE,
        related_name="permissions",
    )
    lock = models.ForeignKey(
        Lock,
        on_delete=models.CASCADE,
        related_name="permissions",
    )
    is_allowed = models.BooleanField(default=True)
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["lock__name", "card__uid"]
        constraints = [
            models.UniqueConstraint(
                fields=["card", "lock"],
                name="unique_card_lock_permission",
            )
        ]

    def __str__(self):
        return f"{self.card.uid} -> {self.lock.device_id}"


class AccessLog(models.Model):
    RESULT_ALLOWED = "allowed"
    RESULT_DENIED = "denied"
    RESULT_CHOICES = [
        (RESULT_ALLOWED, "Дозволено"),
        (RESULT_DENIED, "Заборонено"),
    ]

    REASON_ACCESS_GRANTED = "access_granted"
    REASON_CARD_NOT_FOUND = "card_not_found"
    REASON_CARD_INACTIVE = "card_inactive"
    REASON_LOCK_NOT_FOUND = "lock_not_found"
    REASON_LOCK_INACTIVE = "lock_inactive"
    REASON_PERMISSION_NOT_FOUND = "permission_not_found"
    REASON_PERMISSION_EXPIRED = "permission_expired"
    REASON_SYSTEM_ERROR = "system_error"
    REASON_CHOICES = [
        (REASON_ACCESS_GRANTED, "Доступ дозволено"),
        (REASON_CARD_NOT_FOUND, "Картку не знайдено"),
        (REASON_CARD_INACTIVE, "Картка неактивна"),
        (REASON_LOCK_NOT_FOUND, "Замок не знайдено"),
        (REASON_LOCK_INACTIVE, "Замок неактивний"),
        (REASON_PERMISSION_NOT_FOUND, "Дозвіл не знайдено"),
        (REASON_PERMISSION_EXPIRED, "Час доступу минув"),
        (REASON_SYSTEM_ERROR, "Системна помилка"),
    ]

    uid = models.CharField(max_length=32)
    card = models.ForeignKey(
        NFCCard,
        on_delete=models.SET_NULL,
        related_name="access_logs",
        null=True,
        blank=True,
    )
    lock = models.ForeignKey(
        Lock,
        on_delete=models.SET_NULL,
        related_name="access_logs",
        null=True,
        blank=True,
    )
    card_found = models.BooleanField(default=False)
    result = models.CharField(max_length=10, choices=RESULT_CHOICES)
    reason = models.CharField(max_length=50, choices=REASON_CHOICES)
    raw_request = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.uid} - {self.result}"


class Meeting(models.Model):
    STATUS_SCHEDULED = "scheduled"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Заплановано"),
        (STATUS_COMPLETED, "Завершено"),
        (STATUS_CANCELLED, "Скасовано"),
    ]

    title = models.CharField(max_length=200)
    attendee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="meetings",
    )
    card = models.ForeignKey(
        NFCCard,
        on_delete=models.PROTECT,
        related_name="meetings",
    )
    lock = models.ForeignKey(
        Lock,
        on_delete=models.PROTECT,
        related_name="meetings",
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_SCHEDULED,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="created_meetings",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_at", "lock__name", "attendee__email"]

    def __str__(self):
        return f"{self.title} - {self.attendee.email}"

    @property
    def is_active_now(self):
        now = timezone.localtime()
        return (
            self.status == self.STATUS_SCHEDULED
            and self.starts_at <= now <= self.ends_at
        )

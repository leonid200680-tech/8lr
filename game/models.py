from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UserProfile(TimeStampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    avatar = models.URLField(blank=True, validators=[URLValidator(schemes=["http", "https"])])
    bio = models.CharField(max_length=500, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)

    def __str__(self):
        return str(self.user)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        UserProfile.objects.using(using).create(user=instance)


class GameSession(TimeStampedModel):
    class Difficulty(models.TextChoices):
        EASY = "easy", "Лёгкая"
        NORMAL = "normal", "Обычная"
        HARD = "hard", "Сложная"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    client_id = models.UUIDField()
    difficulty = models.CharField(max_length=6, choices=Difficulty.choices)
    game_state = models.JSONField(default=dict, blank=True)
    score = models.PositiveIntegerField(default=0)
    level = models.PositiveIntegerField(default=1)
    time_played = models.PositiveIntegerField(default=0)
    is_completed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "client_id"], name="unique_session_per_user"),
        ]
        indexes = [models.Index(fields=["user", "-updated_at"])]

    def __str__(self):
        return f"{self.user} / {self.client_id}"


class Leaderboard(TimeStampedModel):
    session = models.OneToOneField(GameSession, on_delete=models.CASCADE)
    score = models.PositiveIntegerField()
    rank = models.PositiveIntegerField("место в момент записи результата")
    date_achieved = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["-score", "date_achieved"])]


class Achievement(TimeStampedModel):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    min_score = models.PositiveIntegerField("порог очков", null=True, blank=True)

    def __str__(self):
        return self.name


class UserAchievement(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    achievement = models.ForeignKey(Achievement, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "achievement"], name="unique_user_achievement"),
        ]

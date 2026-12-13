import json
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers

from .models import GameSession, Leaderboard, UserAchievement, UserProfile


User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)

    class Meta:
        model = User
        fields = ("username", "password")

    def validate_username(self, value):
        return User.normalize_username(value)

    def validate(self, attrs):
        validate_password(attrs["password"], User(username=attrs["username"]))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class PublicProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = UserProfile
        fields = ("username", "avatar", "bio")


class ProfileSerializer(PublicProfileSerializer):
    class Meta(PublicProfileSerializer.Meta):
        fields = (*PublicProfileSerializer.Meta.fields, "date_of_birth")

    def validate_date_of_birth(self, value):
        if value is not None and value > timezone.localdate():
            raise serializers.ValidationError("Дата рождения не может быть в будущем.")
        return value


class GameSessionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="client_id", read_only=True)
    level = serializers.IntegerField(min_value=1, max_value=2_147_483_647)

    class Meta:
        model = GameSession
        fields = (
            "id", "difficulty", "game_state", "score", "level", "time_played",
            "is_completed", "created_at", "updated_at",
        )
        extra_kwargs = {
            field: {"required": True}
            for field in ("game_state", "score", "time_played", "is_completed")
        }

    def validate_game_state(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Ожидается JSON-объект.")
        try:
            data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError) as error:
            raise serializers.ValidationError("Недопустимое значение в состоянии игры.") from error
        # PostgreSQL JSONB не поддерживает нулевой символ даже в экранированном виде.
        if len(data) > 65_536 or re.search(rb"(?<!\\)(?:\\\\)*\\u0000", data):
            raise serializers.ValidationError("Лимит состояния — 64 КиБ. Нулевые символы запрещены.")
        return value


class DifficultyFilter(serializers.Serializer):
    difficulty = serializers.ChoiceField(choices=GameSession.Difficulty.choices, required=False)


class LeaderboardFilter(DifficultyFilter):
    date = serializers.DateField(required=False)


class LeaderboardSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="session.user.username")
    difficulty = serializers.CharField(source="session.difficulty")
    rank = serializers.IntegerField(source="position")

    class Meta:
        model = Leaderboard
        fields = ("rank", "username", "score", "difficulty", "date_achieved")


class UserAchievementSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="achievement.name")
    description = serializers.CharField(source="achievement.description")
    awarded_at = serializers.DateTimeField(source="created_at")

    class Meta:
        model = UserAchievement
        fields = ("name", "description", "awarded_at")

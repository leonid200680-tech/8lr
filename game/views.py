from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery, Sum, Window
from django.db.models.functions import RowNumber
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Achievement, GameSession, Leaderboard, UserAchievement, UserProfile
from .serializers import (
    DifficultyFilter,
    GameSessionSerializer,
    LeaderboardFilter,
    LeaderboardSerializer,
    ProfileSerializer,
    PublicProfileSerializer,
    RegisterSerializer,
    UserAchievementSerializer,
)


RANK_ORDER = ("-score", "date_achieved", "pk")
DAILY_TARGETS = (500, 750, 1000)


class Register(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError:
            # Уникальность имени также проверяет БД при одновременных запросах.
            if get_user_model().objects.filter(username=serializer.validated_data["username"]).exists():
                raise serializers.ValidationError({"username": "Это имя уже занято."})
            raise


class OwnProfile(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer

    def get_object(self):
        profile, _ = UserProfile.objects.get_or_create(user=self.request.user)
        return profile


class PublicProfile(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicProfileSerializer
    queryset = UserProfile.objects.filter(user__is_active=True).select_related("user")
    lookup_field = "user__username"
    lookup_url_kwarg = "username"


class SaveSession(APIView):
    @transaction.atomic
    def put(self, request, session_id):
        serializer = GameSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Блокируем строку пользователя, в том числе при первом запросе с новым UUID.
        user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        saves = GameSession.objects.filter(user=user, client_id=session_id)
        session = saves.first()
        if session and saves.filter(**serializer.validated_data).exists():
            return Response(GameSessionSerializer(session).data)
        if session and session.is_completed:
            return Response(
                {"detail": "Эта сессия уже завершена."},
                status=status.HTTP_409_CONFLICT,
            )

        serializer.instance = session
        saved = serializer.save(user=user, client_id=session_id)
        if saved.is_completed:
            self.record_result(saved)
        code = status.HTTP_200_OK if session else status.HTTP_201_CREATED
        return Response(serializer.data, status=code)

    @staticmethod
    def record_result(session):
        ahead = (
            Leaderboard.objects.filter(score__gte=session.score, session__user__is_active=True)
            .exclude(session__user_id=session.user_id)
            .order_by()
            .values("session__user_id")
            .distinct()
            .count()
        )
        Leaderboard.objects.create(session=session, score=session.score, rank=ahead + 1)
        achievement_ids = Achievement.objects.filter(min_score__lte=session.score).values_list(
            "pk", flat=True,
        )
        UserAchievement.objects.bulk_create(
            [UserAchievement(user_id=session.user_id, achievement_id=pk) for pk in achievement_ids],
            ignore_conflicts=True,
        )


class LatestSession(generics.RetrieveAPIView):
    serializer_class = GameSessionSerializer

    def get_object(self):
        filters = DifficultyFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        saves = GameSession.objects.filter(user=self.request.user, **filters.validated_data)
        latest = saves.order_by("-updated_at", "-pk").first()
        if latest is None:
            raise NotFound("Сохранений пока нет.")
        return latest


class LeaderboardList(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = LeaderboardSerializer

    def get_queryset(self):
        filters = LeaderboardFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        scores = Leaderboard.objects.filter(session__user__is_active=True)
        if difficulty := filters.validated_data.get("difficulty"):
            scores = scores.filter(session__difficulty=difficulty)
        if date := filters.validated_data.get("date"):
            scores = scores.filter(date_achieved__date=date)

        # Выбираем лучший результат игрока уже внутри отфильтрованных строк.
        best = scores.filter(session__user_id=OuterRef("session__user_id")).order_by(*RANK_ORDER)
        return (
            scores.filter(pk=Subquery(best.values("pk")[:1]))
            .annotate(position=Window(RowNumber(), order_by=RANK_ORDER))
            .select_related("session__user")
            .order_by(*RANK_ORDER)
        )


class Achievements(generics.ListAPIView):
    serializer_class = UserAchievementSerializer
    pagination_class = None

    def get_queryset(self):
        return (
            UserAchievement.objects.filter(user=self.request.user)
            .select_related("achievement")
            .order_by("-created_at", "-pk")
        )


class DailyTask(APIView):
    def get(self, request):
        today = timezone.localdate()
        target = DAILY_TARGETS[today.toordinal() % len(DAILY_TARGETS)]
        progress = Leaderboard.objects.filter(
            session__user=request.user, date_achieved__date=today,
        ).aggregate(points=Sum("score", default=0))["points"]
        return Response({
            "date": today,
            "description": f"Набери {target} очков за день в завершённых играх.",
            "target_score": target,
            "progress": progress,
            "is_completed": progress >= target,
        })

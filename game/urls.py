from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views


urlpatterns = [
    path("auth/register/", views.Register.as_view(), name="register"),
    path("auth/login/", TokenObtainPairView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="refresh"),
    path("profile/me/", views.OwnProfile.as_view(), name="own-profile"),
    path("profiles/<str:username>/", views.PublicProfile.as_view(), name="public-profile"),
    path("saves/latest/", views.LatestSession.as_view(), name="latest-save"),
    path("saves/<uuid:session_id>/", views.SaveSession.as_view(), name="save"),
    path("leaderboard/", views.LeaderboardList.as_view(), name="leaderboard"),
    path("achievements/", views.Achievements.as_view(), name="achievements"),
    path("daily-task/", views.DailyTask.as_view(), name="daily-task"),
]

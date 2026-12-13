from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from .models import Achievement, GameSession, Leaderboard, UserAchievement


User = get_user_model()
PASSWORD = "test-runner-58!copper"


class GameTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="+runner", password=PASSWORD)

    def save_result(self, score, difficulty="normal", session_id=None, is_completed=True):
        return self.client.put(
            reverse("save", args=[session_id or uuid4()]),
            {
                "difficulty": difficulty,
                "game_state": {"checkpoint": 2},
                "score": score,
                "level": 2,
                "time_played": 45,
                "is_completed": is_completed,
            },
            format="json",
        )

    def test_jwt_and_profile_privacy(self):
        credentials = {"username": "player", "password": PASSWORD}
        register = reverse("register")
        self.assertEqual(self.client.post(register, credentials).status_code, 201)
        duplicate = self.client.post(register, {**credentials, "username": "ｐｌａｙｅｒ"})
        self.assertEqual(duplicate.status_code, 400)
        self.assertNotEqual(User.objects.get(username="player").password, PASSWORD)
        login = self.client.post(reverse("login"), credentials)
        refresh = self.client.post(reverse("refresh"), {"refresh": login.data["refresh"]})
        self.assertEqual(refresh.status_code, 200)

        self.assertEqual(self.client.get(reverse("own-profile")).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh.data['access']}")
        change = self.client.patch(
            reverse("own-profile"), {"date_of_birth": "2000-01-01", "bio": "<b>Игрок</b>"},
        )
        self.assertEqual(change.data["date_of_birth"], "2000-01-01")
        self.client.credentials()
        public = self.client.get(reverse("public-profile", args=["player"]))
        self.assertEqual(public.data["bio"], "<b>Игрок</b>")
        self.assertNotIn("date_of_birth", public.data)
        self.assertEqual(self.client.get(reverse("latest-save")).status_code, 401)

    def test_finished_save_retry_does_not_duplicate_score_or_awards(self):
        self.client.force_authenticate(self.user)
        session_id = uuid4()
        self.assertEqual(self.save_result(30, session_id=session_id, is_completed=False).status_code, 201)
        self.assertEqual(self.client.get(reverse("latest-save")).data["score"], 30)
        self.assertEqual(self.save_result(1000, session_id=session_id).status_code, 200)
        self.assertEqual(self.save_result(1000, session_id=session_id).status_code, 200)
        self.assertEqual(self.save_result(2000, session_id=session_id).status_code, 409)
        self.assertEqual(Leaderboard.objects.count(), 1)
        self.assertEqual(len(self.client.get(reverse("achievements")).data), 2)
        self.assertEqual(self.client.get(reverse("daily-task")).data["progress"], 1000)

        self.client.force_authenticate(User.objects.create_user(username="other"))
        self.assertEqual(self.client.get(reverse("latest-save")).status_code, 404)

    def test_guest_ranking_uses_best_result_inside_filters(self):
        self.client.force_authenticate(self.user)
        self.save_result(500, "hard")
        Leaderboard.objects.update(date_achieved=timezone.now() - timedelta(days=1))
        self.save_result(300, "easy")
        other = User.objects.create_user(username="other")
        self.client.force_authenticate(other)
        self.save_result(200, "hard")
        self.save_result(250, "hard")
        self.client.force_authenticate(None)

        url = reverse("leaderboard")
        results = self.client.get(url).data["results"]
        self.assertEqual([(row["rank"], row["score"]) for row in results], [(1, 500), (2, 250)])
        query = {"difficulty": "hard", "date": timezone.localdate().isoformat()}
        results = self.client.get(url, query).data["results"]
        self.assertEqual([(row["rank"], row["score"]) for row in results], [(1, 250)])

    def test_admin_exports_chosen_columns_and_assigns_achievement(self):
        self.client.force_authenticate(self.user)
        self.save_result(75)
        self.client.force_authenticate(None)
        self.client.force_login(User.objects.create_superuser(username="admin", password=PASSWORD))
        award = Achievement.objects.create(name="Ручная награда")
        response = self.client.post(reverse("admin:game_userachievement_add"), {
            "user": self.user.pk, "achievement": award.pk, "_save": "1",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(UserAchievement.objects.filter(user=self.user, achievement=award).exists())

        new_password = "new-password-93!violet"
        response = self.client.post(reverse("admin:auth_user_password_change", args=[self.user.pk]), {
            "password1": new_password, "password2": new_password,
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))

        url = reverse("admin:game_gamesession_changelist")
        selection = {"action": "export_xlsx", "_selected_action": GameSession.objects.get().pk}
        self.assertContains(self.client.post(url, selection), "Поля отчёта")
        response = self.client.post(url, {
            **selection, "download": "1", "columns": ["user__username", "score"],
        })
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(list(workbook.active.values), [("Игрок", "Очки"), ("+runner", 75)])
        self.assertEqual(workbook.active["A2"].data_type, "s")

from datetime import datetime
from io import BytesIO

from django import forms
from django.contrib import admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.http import FileResponse
from django.template.response import TemplateResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell

from .models import Achievement, GameSession, Leaderboard, UserAchievement, UserProfile


EXPORT_COLUMNS = {
    "user__username": "Игрок",
    "client_id": "UUID сессии",
    "created_at": "Создана (UTC)",
    "updated_at": "Обновлена (UTC)",
    "difficulty": "Сложность",
    "score": "Очки",
    "level": "Уровень",
    "time_played": "Время игры (с)",
    "is_completed": "Завершена",
}


class ExportForm(forms.Form):
    columns = forms.MultipleChoiceField(
        label="Поля отчёта",
        choices=EXPORT_COLUMNS.items(),
        widget=forms.CheckboxSelectMultiple,
        initial=("user__username", "updated_at", "score"),
    )


class ExistingOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyAdmin(ExistingOnlyAdmin):
    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UserProfile)
class UserProfileAdmin(ExistingOnlyAdmin):
    list_display = ("user", "updated_at")
    search_fields = ("user__username", "bio")
    readonly_fields = ("user",)


@admin.register(GameSession)
class GameSessionAdmin(ReadOnlyAdmin):
    list_display = ("user", "difficulty", "score", "level", "is_completed", "updated_at")
    list_filter = ("difficulty", "is_completed", "updated_at")
    list_select_related = ("user",)
    search_fields = ("user__username",)
    ordering = ("-updated_at",)
    actions = ("export_xlsx",)

    @admin.action(permissions=["view"], description="Выгрузить выбранные сессии в XLSX")
    def export_xlsx(self, request, queryset):
        form = ExportForm(request.POST if "download" in request.POST else None)
        if form.is_valid():
            return self.build_report(queryset, form.cleaned_data["columns"])

        return TemplateResponse(request, "admin/game/session_export.html", {
            **self.admin_site.each_context(request),
            "title": "Экспорт игровых сессий",
            "form": form,
            "selected": request.POST.getlist(ACTION_CHECKBOX_NAME),
            "checkbox_name": ACTION_CHECKBOX_NAME,
            "select_across": request.POST.get("select_across", "0"),
        })

    @staticmethod
    def build_report(queryset, columns):
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Игровые сессии")
        sheet.append([EXPORT_COLUMNS[column] for column in columns])

        for values in queryset.values_list(*columns).iterator():
            row = []
            for column, value in zip(columns, values):
                if isinstance(value, datetime):
                    value = timezone.localtime(value).replace(tzinfo=None)
                if column == "client_id":
                    value = str(value)
                if isinstance(value, str):
                    # Excel должен читать пользовательские строки как текст.
                    value = WriteOnlyCell(sheet, value=value)
                    value.data_type = "s"
                row.append(value)
            sheet.append(row)

        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return FileResponse(output, as_attachment=True, filename="game-sessions.xlsx")


@admin.register(Leaderboard)
class LeaderboardAdmin(ReadOnlyAdmin):
    list_display = ("session", "score", "rank", "date_achieved")
    list_select_related = ("session__user",)
    ordering = ("-score", "date_achieved")


@admin.register(Achievement)
class AchievementAdmin(admin.ModelAdmin):
    list_display = ("name", "min_score")
    search_fields = ("name",)


@admin.register(UserAchievement)
class UserAchievementAdmin(admin.ModelAdmin):
    list_display = ("user", "achievement", "created_at")
    list_select_related = ("user", "achievement")
    autocomplete_fields = ("user", "achievement")
    search_fields = ("user__username", "achievement__name")

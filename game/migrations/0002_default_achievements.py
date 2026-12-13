from django.db import migrations


ACHIEVEMENTS = {
    "Первый финиш": ("Заверши первую игровую сессию.", 0),
    "Тысяча очков": ("Набери 1000 очков за одну завершённую игру.", 1000),
}


def seed_achievements(apps, schema_editor):
    achievement = apps.get_model("game", "Achievement")
    for name, (description, min_score) in ACHIEVEMENTS.items():
        achievement.objects.using(schema_editor.connection.alias).get_or_create(
            name=name, defaults={"description": description, "min_score": min_score},
        )


class Migration(migrations.Migration):
    dependencies = [("game", "0001_initial")]
    operations = [migrations.RunPython(seed_achievements, migrations.RunPython.noop)]

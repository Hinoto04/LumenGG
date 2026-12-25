import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('battlelog', '0042_game_highlights'),
    ]

    operations = [
        migrations.CreateModel(
            name='SimulatorRivalHabits',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('habits', models.JSONField(blank=True, default=dict)),
                ('games', models.PositiveIntegerField(default=0)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='rival_habits', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'AI가 기억하는 버릇',
                'verbose_name_plural': 'AI가 기억하는 버릇',
            },
        ),
    ]

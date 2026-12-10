import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('battlelog', '0036_simulator_ai_deck'),
        ('tournament', '0012_online_play'),
    ]

    operations = [
        migrations.AddField(
            model_name='tournamentparticipant',
            name='ai_deck',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='tournament_entries', to='battlelog.simulatoraideck'),
        ),
    ]

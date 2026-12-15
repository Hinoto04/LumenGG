from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tournament', '0013_participant_ai_deck'),
    ]

    operations = [
        migrations.AddField(
            model_name='tournament',
            name='later_round_from',
            field=models.SmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='tournament',
            name='later_round_set_count',
            field=models.PositiveSmallIntegerField(choices=[(3, 'Bo3 (3판 2선승)'), (5, 'Bo5 (5판 3선승)')], default=3),
        ),
    ]

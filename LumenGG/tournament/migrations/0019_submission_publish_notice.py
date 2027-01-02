from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tournament', '0018_deck_submission_source'),
    ]

    operations = [
        migrations.AddField(
            model_name='tournamentdecksubmission',
            name='publish_notice',
            field=models.BooleanField(default=False),
        ),
    ]

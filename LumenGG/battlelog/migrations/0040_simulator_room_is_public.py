from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('battlelog', '0039_saved_replay'),
    ]

    operations = [
        migrations.AddField(
            model_name='simulatorroom',
            name='is_public',
            field=models.BooleanField(default=False),
        ),
        migrations.AddIndex(
            model_name='simulatorroom',
            index=models.Index(fields=['is_public', 'status', 'created_at'], name='battlelog_room_public_idx'),
        ),
    ]

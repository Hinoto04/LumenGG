from django.db import migrations, models


def mark_copies(apps, schema_editor):
    """제출할 때 만든 복사본(원본이 적힌 제출 덱)에 표시한다."""
    Submission = apps.get_model('tournament', 'TournamentDeckSubmission')
    copies = list(Submission.objects.filter(source_deck__isnull=False).values_list('deck_id', flat=True))
    apps.get_model('deck', 'Deck').objects.filter(pk__in=copies).update(tournament_copy=True)


class Migration(migrations.Migration):

    dependencies = [
        ('deck', '0019_admin_labels'),
        ('tournament', '0018_deck_submission_source'),
    ]

    operations = [
        migrations.AddField(
            model_name='deck',
            name='tournament_copy',
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.RunPython(mark_copies, migrations.RunPython.noop),
    ]

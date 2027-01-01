import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('deck', '0019_admin_labels'),
        ('tournament', '0017_admin_labels'),
    ]

    operations = [
        migrations.AddField(
            model_name='tournamentdecksubmission',
            name='source_deck',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='deck.deck'),
        ),
    ]

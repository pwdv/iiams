from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('simulation', '0004_inventorytransaction_simulation__created_1432c5_idx_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='sensorreading',
            name='ai_is_anomaly',
            field=models.BooleanField(
                blank=True,
                help_text='Isolation Forest result; blank when no trained model was available.',
                null=True,
            ),
        ),
    ]

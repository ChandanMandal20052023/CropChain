from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("blockchain", "0003_fabrictransaction_milestone_event"),
        ("quality", "0003_qualityinspection"),
    ]

    operations = [
        migrations.AddField(
            model_name="fabrictransaction",
            name="quality_inspection",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="blockchain_transactions",
                to="quality.qualityinspection",
            ),
        )
    ]

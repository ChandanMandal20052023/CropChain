from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("traceability", "0002_alter_milestoneevent_blockchain_status")]

    operations = [
        migrations.AlterField(
            model_name="milestoneevent",
            name="blockchain_status",
            field=models.CharField(
                choices=[
                    ("NOT_SUBMITTED", "Not submitted"),
                    ("PENDING", "Pending"),
                    ("SUBMITTED", "Submitted"),
                    ("COMMITTED", "Committed"),
                    ("CONFIRMED", "Confirmed"),
                    ("INVALID", "Invalid"),
                    ("UNKNOWN", "Unknown"),
                    ("FAILED", "Failed"),
                ],
                db_index=True,
                default="NOT_SUBMITTED",
                max_length=20,
            ),
        )
    ]

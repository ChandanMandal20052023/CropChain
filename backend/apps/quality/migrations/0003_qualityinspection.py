from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_organization_membership"),
        ("batches", "0001_initial"),
        ("quality", "0002_certificate_content_type_certificate_size_bytes"),
    ]

    operations = [
        migrations.CreateModel(
            name="QualityInspection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("inspection_type", models.CharField(max_length=120)),
                ("result", models.CharField(choices=[("PASSED", "Passed"), ("FAILED", "Failed"), ("CONDITIONAL", "Conditional")], max_length=20)),
                ("evidence_hash", models.CharField(blank=True, max_length=64)),
                ("details", models.TextField(blank=True)),
                ("blockchain_tx_id", models.CharField(blank=True, max_length=128)),
                ("blockchain_status", models.CharField(db_index=True, default="NOT_SUBMITTED", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inspections", to="batches.batch")),
                ("inspector", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inspections", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at", "-id"]},
        )
    ]

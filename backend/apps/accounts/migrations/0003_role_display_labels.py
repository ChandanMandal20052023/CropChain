from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_organization_membership")]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("admin", "Administrator"),
                    ("farmer", "Farmer"),
                    ("supplier", "Collection Center"),
                    ("warehouse", "Warehouse"),
                    ("transporter", "Transporter"),
                    ("processor", "Processing Unit"),
                    ("inspector", "Quality Inspector"),
                    ("retailer", "Distribution"),
                    ("consumer", "Consumer"),
                ],
                db_index=True,
                default="consumer",
                max_length=20,
            ),
        ),
    ]

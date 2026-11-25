from django.db import migrations, models
import django.db.models.deletion


def backfill_memberships(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Organization = apps.get_model("accounts", "Organization")
    Membership = apps.get_model("accounts", "OrganizationMembership")
    for user in User.objects.exclude(organization="").iterator():
        name = user.organization.strip()
        if not name:
            continue
        organization, _ = Organization.objects.get_or_create(name=name)
        # The old free-form value was profile metadata, not a verified tenant
        # grant. Preserve it for review but require an administrator to activate.
        Membership.objects.get_or_create(
            user_id=user.pk,
            organization_id=organization.pk,
            defaults={"is_active": False},
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="Organization",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=150, unique=True)),
                ("fabric_msp_id", models.CharField(blank=True, max_length=120, null=True, unique=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="OrganizationMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(blank=True, max_length=100)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="memberships", to="accounts.organization")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="organization_memberships", to="accounts.user")),
            ],
        ),
        migrations.AddConstraint(
            model_name="organizationmembership",
            constraint=models.UniqueConstraint(fields=("user", "organization"), name="accounts_unique_org_member"),
        ),
        migrations.AddField(
            model_name="user",
            name="organizations",
            field=models.ManyToManyField(blank=True, related_name="members", through="accounts.OrganizationMembership", to="accounts.organization"),
        ),
        migrations.RunPython(backfill_memberships, migrations.RunPython.noop),
    ]

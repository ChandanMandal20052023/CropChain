"""Create local-only accounts for exercising every dashboard persona."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


PERSONAS = (
    (User.Role.ADMIN, "Avery", "Admin", "CropChain Demo Admin"),
    (User.Role.FARMER, "Fari", "Farmer", "Green Valley Farm"),
    (User.Role.SUPPLIER, "Sam", "Supplier", "Central Collection Center"),
    (User.Role.WAREHOUSE, "Wren", "Warehouse", "Northside Warehouse"),
    (User.Role.TRANSPORTER, "Terry", "Transporter", "Harvest Logistics"),
    (User.Role.PROCESSOR, "Pia", "Processor", "Harvest Foods"),
    (User.Role.INSPECTOR, "Indra", "Inspector", "CropChain Quality Lab"),
    (User.Role.RETAILER, "Ravi", "Retailer", "Fresh Market"),
    (User.Role.CONSUMER, "Casey", "Consumer", ""),
)
DEFAULT_PASSWORD = "CropChainDemo!2026"


class Command(BaseCommand):
    help = "Seed local development login personas for every dashboard role."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=DEFAULT_PASSWORD,
            help="Password shared by the seeded persona accounts.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Persona accounts can only be seeded when DEBUG=True.")

        password = options["password"]
        if len(password) < 8:
            raise CommandError("Persona password must be at least 8 characters.")

        for role, first_name, last_name, organization in PERSONAS:
            email = f"{role}@cropchain.example.com"
            user, _ = User.objects.update_or_create(
                email=email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "role": role,
                    "organization": organization,
                    "is_active": True,
                    "is_verified": True,
                    "is_staff": role == User.Role.ADMIN,
                    "is_superuser": False,
                },
            )
            user.set_password(password)
            user.save(update_fields=["password", "updated_at"])
            self.stdout.write(f"Seeded {role}: {email}")

        self.stdout.write(self.style.SUCCESS("All dashboard personas are ready."))

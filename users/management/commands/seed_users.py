import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils.crypto import get_random_string

from users.models import Department

User = get_user_model()
SEED_USERS = [
    (
        "admin",
        "System",
        "Admin",
        "admin@iiams.local",
        User.Role.ADMIN,
        True,
        True,
        "IT Department",
    ),
    (
        "manager",
        "Sara",
        "Alqahtani",
        "manager@iiams.local",
        User.Role.MANAGER,
        False,
        True,
        "Operations",
    ),
    (
        "warehouse",
        "Faisal",
        "Alharbi",
        "warehouse@iiams.local",
        User.Role.WAREHOUSE,
        False,
        False,
        "Warehouse",
    ),
    (
        "procurement",
        "Noura",
        "Alotaibi",
        "procurement@iiams.local",
        User.Role.PROCUREMENT,
        False,
        False,
        "Procurement",
    ),
    (
        "technician",
        "Yousef",
        "Alzahrani",
        "technician@iiams.local",
        User.Role.TECHNICIAN,
        False,
        False,
        "Maintenance",
    ),
    (
        "auditor",
        "Reem",
        "Alshehri",
        "auditor@iiams.local",
        User.Role.AUDITOR,
        False,
        False,
        "Internal Audit",
    ),
]


class Command(BaseCommand):
    """Create one demo user for each IIAMS role."""

    help = "Create one demo user for each IIAMS role."

    def handle(self, *args, **options):
        initial_passwords = []
        configured_password = os.environ.get("DEMO_PASSWORD")

        for (
            username,
            first_name,
            last_name,
            email,
            role,
            is_super,
            is_staff,
            dept_name,
        ) in SEED_USERS:
            department, _ = Department.objects.get_or_create(
                dept_name=dept_name,
                defaults={"location": "Riyadh, Saudi Arabia"},
            )

            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "email": email,
                    "role": role,
                    "department": department,
                    "is_superuser": is_super,
                    "is_staff": is_staff,
                    "is_active": True,
                },
            )

            if created:
                password = configured_password or get_random_string(24)
                user.set_password(password)
                user.save()
                if not configured_password:
                    initial_passwords.append((username, password))
                status = "created"

            elif username == "admin" and configured_password:
                user.set_password(configured_password)
                user.save(update_fields=["password"])
                status = "password reset"

            else:
                status = "already exists; password preserved"

            self.stdout.write(
                self.style.SUCCESS(f"{username}: {status}")
            )

        system_user, _ = User.objects.get_or_create(
            username="system",
            defaults={
                "first_name": "System",
                "last_name": "Automation",
                "role": User.Role.ADMIN,
                "is_active": False,
                "is_staff": False,
                "is_superuser": False,
            },
        )

        system_user.is_active = False
        system_user.set_unusable_password()
        system_user.save()

        self.stdout.write(
            self.style.SUCCESS(
                "Demo accounts are ready. Existing passwords were preserved."
            )
        )

        if initial_passwords:
            self.stdout.write(
                "Initial passwords for newly created accounts:"
            )
            for username, password in initial_passwords:
                self.stdout.write(f"  {username}: {password}")

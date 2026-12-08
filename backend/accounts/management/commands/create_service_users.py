"""Create REVIEWER and AGENT_SERVICE accounts (these roles cannot self-register)."""

import os

from django.core.management.base import BaseCommand

from accounts.models import Role, User


class Command(BaseCommand):
    help = "Create or update the reviewer and agent-service accounts from environment variables."

    def handle(self, *args, **options):
        specs = [
            ("REVIEWER", Role.REVIEWER, "reviewer", "reviewer@tuniskill.local"),
            ("AGENT_SERVICE", Role.AGENT_SERVICE, "agent-service", "agent@tuniskill.local"),
        ]
        for prefix, role, default_name, default_email in specs:
            username = os.environ.get(f"{prefix}_USERNAME", default_name)
            password = os.environ.get(f"{prefix}_PASSWORD")
            if not password:
                self.stdout.write(f"skip {username}: {prefix}_PASSWORD not set")
                continue
            user, created = User.objects.get_or_create(
                username=username, defaults={"email": default_email, "role": role}
            )
            user.role = role
            user.set_password(password)
            user.save()
            self.stdout.write(f"{'created' if created else 'updated'} {username} ({role})")

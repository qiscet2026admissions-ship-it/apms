import json
import time

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.assistant import services
from apps.core import roles


class Command(BaseCommand):
    help = "Ask the assistant a question as a user, showing the tools it used (for checking answers)."

    def add_arguments(self, parser):
        parser.add_argument("login_id")
        parser.add_argument("question")
        parser.add_argument("--role", help="Role to answer as, e.g. MENTOR. Default: the user's first role.")

    def handle(self, login_id, question, role=None, **options):
        user = User.objects.filter(login_id=login_id).first()
        if user is None:
            raise CommandError(f"No user {login_id}.")
        held = roles.held_roles(user)
        role = role or (held[0] if held else None)
        if role not in held:
            raise CommandError(f"{login_id} does not hold {role}.")
        started = time.monotonic()
        reply = services.ask(user, role, question)
        for used in reply.tools_used:
            mark = f"  ✗ {used['error']}" if used["error"] else ""
            self.stdout.write(f"  tool {used['name']}({json.dumps(used['arguments'], ensure_ascii=False)}){mark}")
        self.stdout.write(f"{reply.content}\n  [{time.monotonic() - started:.1f}s, {reply.tokens} tokens]")

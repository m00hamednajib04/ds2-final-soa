import time

from django.core.management.base import BaseCommand

from workflows.worker import WORKER_ID, claim_next, process


class Command(BaseCommand):
    help = "Process queued and resumed LangGraph executions."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="drain the queue then exit")
        parser.add_argument("--poll", type=float, default=1.0)

    def handle(self, *args, once=False, poll=1.0, **options):
        self.stdout.write(f"workflow worker {WORKER_ID} started")
        while True:
            execution = claim_next()
            if execution is None:
                if once:
                    return
                time.sleep(poll)
                continue
            done = process(execution)
            self.stdout.write(f"execution {done.pk}: {done.status} ({done.current_node})")

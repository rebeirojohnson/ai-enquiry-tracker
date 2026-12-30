import signal
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from inbox.ai import process_next


class Command(BaseCommand):
    help = 'Watch pending enquiries and generate drafts in the background.'

    def handle(self, *args, **options):
        stop = Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())

        if not settings.OPENAI_API_KEY:
            self.stderr.write('OPENAI_API_KEY is not configured; leaving enquiries pending.')
            stop.wait()
            return

        self.stdout.write('Watching for pending enquiries.')
        while not stop.is_set():
            close_old_connections()
            try:
                if not process_next():
                    stop.wait(2)
            except DatabaseError:
                self.stderr.write('Could not process the draft queue; check database connectivity and migrations.')
                stop.wait(5)

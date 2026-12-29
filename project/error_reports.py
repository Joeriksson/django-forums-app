"""The mails that ADMINS get about errors: what they hold and how many are sent (LOGGING in base.py)."""

import logging
import threading
import time

from django.views.debug import SafeExceptionReporterFilter


class NoPostValuesFilter(SafeExceptionReporterFilter):
    """
    Error mails name the fields of a posted form, never their values. For the whole site:
    a view's own `sensitive_post_parameters` doesn't apply to an error raised before it.
    The debug page in development (DEBUG) still shows them.
    """

    def get_post_parameters(self, request):
        if request is None or not self.is_active(request):
            return super().get_post_parameters(request)
        return {name: self.cleansed_substitute for name in request.POST}


class ErrorMailLimit(logging.Filter):
    """
    Lets through at most `limit` errors per `seconds` in each process, for the handler that
    mails them; the log still has every error. Counted in memory, not in the cache: Redis
    being down is one of the errors to report.
    """

    def __init__(self, limit=10, seconds=3600):
        super().__init__()
        self.limit = limit
        self.seconds = seconds
        self.sent = []
        # Handlers call their filters outside their own lock, and gunicorn runs threads
        self.lock = threading.Lock()

    def filter(self, record):
        now = time.monotonic()
        with self.lock:
            self.sent = [sent for sent in self.sent if now - sent < self.seconds]
            if len(self.sent) >= self.limit:
                return False
            self.sent.append(now)
            return True

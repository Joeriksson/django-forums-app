"""
The security log: who logged in, failed to, or changed a password or two-factor setting.

One line per event on the `security` logger, as `event key=value ...`, with the
user's id and the client's address. Never log passwords, codes, tokens or
invitation keys here.
"""

import logging

from allauth.account import signals as account_signals
from allauth.account.adapter import get_adapter
from allauth.mfa import signals as mfa_signals
from django.contrib.auth import signals as auth_signals
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

logger = logging.getLogger('security')

MAX_TEXT_LENGTH = 100


def quoted(text):
    """Text that a visitor typed: cut short, and escaped so it can't start a line of its own."""
    return repr(str(text)[:MAX_TEXT_LENGTH])


def client_ip(request):
    # Management commands and some tests have no request
    if request is None:
        return None
    try:
        # Same address as allauth's rate limits use (ALLAUTH_TRUSTED_PROXY_COUNT)
        return get_adapter().get_client_ip(request)
    except PermissionDenied:
        return None


def log_event(event, request=None, level=logging.INFO, **fields):
    fields['ip'] = client_ip(request)
    details = ' '.join(f'{key}={value}' for key, value in fields.items() if value is not None)
    logger.log(level, '%s %s', event, details)


def log_moderation(request, action, obj):
    """Record a change to a thread or post made by someone other than its author."""
    if obj.user_id != request.user.pk:
        log_event(
            'moderation',
            request,
            action=action,
            user=request.user.pk,
            object=obj._meta.model_name,
            id=obj.pk,
            owner=obj.user_id,
        )


def log_thread_deleted(request, pk, author_id, replies):
    """
    Record that an author deleted their own thread, if replies by others went with it:
    `replies`, counted before. A moderator's deletion is in log_moderation().
    """
    if replies and author_id == request.user.pk:
        log_event('thread_deleted', request, user=author_id, thread=pk, replies=replies)


# Refused (also: not logged in) and rate limited
DENIED_STATUS_CODES = {401, 403, 429}


class DeniedRequestLogMiddleware:
    """Log every refused request with the user: Django's own log line doesn't name them."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code in DENIED_STATUS_CODES:
            # After the view, so a user that the API found by token is known too
            user = getattr(request, 'user', None)
            log_event(
                'denied',
                request,
                level=logging.WARNING,
                status=response.status_code,
                user=user.pk if user is not None and user.is_authenticated else None,
                method=request.method,
                path=quoted(request.path),
            )
        return response


@receiver(auth_signals.user_logged_in, dispatch_uid='audit_login')
def log_login(request, user, **kwargs):
    log_event('login', request, user=user.pk)


@receiver(auth_signals.user_logged_out, dispatch_uid='audit_logout')
def log_logout(request, user, **kwargs):
    if user is not None:
        log_event('logout', request, user=user.pk)


@receiver(auth_signals.user_login_failed, dispatch_uid='audit_login_failed')
def log_login_failed(credentials, request=None, **kwargs):
    # Django has already masked the password
    address = credentials.get('email') or credentials.get('username') or ''
    log_event('login_failed', request, level=logging.WARNING, email=quoted(address))


@receiver(account_signals.user_signed_up, dispatch_uid='audit_signup')
def log_signup(request, user, **kwargs):
    log_event('signup', request, user=user.pk)


@receiver(account_signals.password_set, dispatch_uid='audit_password_set')
def log_password_set(request, user, **kwargs):
    log_event('password_set', request, user=user.pk)


@receiver(account_signals.password_changed, dispatch_uid='audit_password_changed')
def log_password_changed(request, user, **kwargs):
    log_event('password_changed', request, user=user.pk)


@receiver(account_signals.password_reset, dispatch_uid='audit_password_reset')
def log_password_reset(request, user, **kwargs):
    log_event('password_reset', request, user=user.pk)


@receiver(account_signals.email_changed, dispatch_uid='audit_email_changed')
def log_email_changed(request, user, **kwargs):
    log_event('email_changed', request, user=user.pk)


# The three below never log the address itself
@receiver(account_signals.email_added, dispatch_uid='audit_email_added')
def log_email_added(request, user, **kwargs):
    log_event('email_added', request, user=user.pk)


@receiver(account_signals.email_confirmed, dispatch_uid='audit_email_confirmed')
def log_email_confirmed(request, email_address, **kwargs):
    log_event('email_confirmed', request, user=email_address.user_id)


@receiver(account_signals.email_removed, dispatch_uid='audit_email_removed')
def log_email_removed(request, user, **kwargs):
    log_event('email_removed', request, user=user.pk)


@receiver(mfa_signals.authenticator_added, dispatch_uid='audit_mfa_added')
def log_authenticator_added(request, user, authenticator, **kwargs):
    log_event('mfa_added', request, user=user.pk, type=authenticator.type)


@receiver(mfa_signals.authenticator_removed, dispatch_uid='audit_mfa_removed')
def log_authenticator_removed(request, user, authenticator, **kwargs):
    log_event('mfa_removed', request, level=logging.WARNING, user=user.pk, type=authenticator.type)


@receiver(mfa_signals.authenticator_reset, dispatch_uid='audit_mfa_reset')
def log_authenticator_reset(request, user, authenticator, **kwargs):
    log_event('mfa_reset', request, user=user.pk, type=authenticator.type)


@receiver(mfa_signals.authentication_failed, dispatch_uid='audit_mfa_failed')
def log_mfa_failed(request, user, **kwargs):
    log_event('mfa_failed', request, level=logging.WARNING, user=user.pk)

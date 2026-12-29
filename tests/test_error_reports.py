"""The mails to ADMINS about errors: what they hold, how many are sent, and which errors send one."""

import logging
import socket
import threading
import time

import pytest
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, RequestFactory
from django.utils.log import AdminEmailHandler
from django.views import debug
from kombu.exceptions import OperationalError

from project.utils import queue_task
from users.tasks import send_welcome_email_task

User = get_user_model()

# An address, so that the password reset form accepts it too
TYPED = 'typed-by-a-member@example.com'


def mail_handler(name='django'):
    (handler,) = [h for h in logging.getLogger(name).handlers if isinstance(h, AdminEmailHandler)]
    return handler


@pytest.fixture(autouse=True)
def admins(settings):
    """Someone to mail, and a full hour's allowance: errors in other tests count too."""
    settings.ADMINS = [('admin@example.com', 'admin@example.com')]

    def reset():
        for log_filter in mail_handler().filters:
            if hasattr(log_filter, 'sent'):
                log_filter.sent.clear()

    reset()
    yield
    reset()


@pytest.fixture
def cache_down(settings):
    settings.CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': 'redis://127.0.0.1:1/0',
        }
    }


@pytest.fixture
def visitor():
    return Client(raise_request_exception=False)


@pytest.fixture
def member(db):
    return User.objects.create_user(username='anna', email='anna@example.com', password='x')


def assert_mailed_without_values(field):
    (message,) = mail.outbox
    assert TYPED not in message.subject
    assert TYPED not in message.body
    # The name still helps to find the error
    assert f'{field} = ' in message.body


# What the mails hold


@pytest.mark.parametrize(
    'url, field, data',
    [
        ('/accounts/login/', 'password', {'login': 'anna@example.com'}),
        ('/accounts/signup/', 'password1', {'email': 'new@example.com', 'first_name': 'New'}),
        ('/accounts/password/reset/', 'email', {}),
    ],
)
def test_error_mail_has_no_values_from_a_visitors_form(db, cache_down, visitor, url, field, data):
    resp = visitor.post(url, {**data, field: TYPED})

    assert resp.status_code == 500
    assert_mailed_without_values(field)


@pytest.mark.parametrize(
    'url, field',
    [
        ('/accounts/password/change/', 'oldpassword'),
        ('/accounts/reauthenticate/', 'password'),
    ],
)
def test_error_mail_has_no_values_from_a_members_form(cache_down, visitor, member, url, field):
    visitor.force_login(member)

    resp = visitor.post(url, {field: TYPED})

    assert resp.status_code == 500
    assert_mailed_without_values(field)


# These go on without Redis (forums/throttling.py), so something else fails
@pytest.mark.parametrize(
    'url, broken',
    [
        ('/forums/preview/', 'forums.views.render_markdown'),
        ('/messages/{other}/', 'conversations.views.send'),
    ],
)
def test_error_mail_has_no_values_from_a_members_text(visitor, member, monkeypatch, url, broken):
    def fail(*args, **kwargs):
        raise RuntimeError('Broken')

    monkeypatch.setattr(broken, fail)
    other = User.objects.create_user(username='bo', email='bo@example.com', password='x')
    visitor.force_login(member)

    resp = visitor.post(url.format(other=other.pk), {'text': TYPED})

    assert resp.status_code == 500
    assert_mailed_without_values('text')


def test_a_form_that_is_too_large_is_still_reported(db, visitor):
    body = 'password=' + 'a' * (django_settings.DATA_UPLOAD_MAX_MEMORY_SIZE + 1)

    resp = visitor.post(
        '/accounts/login/', body, content_type='application/x-www-form-urlencoded'
    )

    assert resp.status_code == 400
    assert len(mail.outbox) == 1


def test_an_error_outside_a_request_is_still_mailed():
    logging.getLogger('django').error('No request here')

    assert len(mail.outbox) == 1


def test_the_debug_page_in_development_shows_the_values(settings):
    settings.DEBUG = True
    request = RequestFactory().post('/', {'text': TYPED})

    shown = debug.get_default_exception_reporter_filter().get_post_parameters(request)

    assert shown['text'] == TYPED


# How many are sent


def test_error_mails_are_limited_while_the_log_has_every_error(caplog):
    for number in range(50):
        logging.getLogger('django.request').error('Error %d', number)

    assert len(mail.outbox) == 10
    assert len([r for r in caplog.records if r.name == 'django.request']) == 50


def test_error_mails_are_sent_again_after_an_hour(monkeypatch):
    from project import error_reports

    now = 1000.0
    monkeypatch.setattr(error_reports.time, 'monotonic', lambda: now)
    logger = logging.getLogger('django.request')
    for _ in range(11):
        logger.error('Error')
    assert len(mail.outbox) == 10

    now += 3599
    logger.error('Error')
    assert len(mail.outbox) == 10

    now += 1
    logger.error('Error')
    assert len(mail.outbox) == 11


def test_the_limit_holds_for_errors_at_the_same_moment():
    from project.error_reports import ErrorMailLimit

    limit = ErrorMailLimit(limit=10)
    start = threading.Barrier(20)
    passed = []

    def errors():
        start.wait()
        for _ in range(50):
            if limit.filter(None):
                passed.append(1)

    threads = [threading.Thread(target=errors) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(passed) == 10


# Which errors send one


@pytest.fixture
def broker_down(monkeypatch):
    def fail(*args, **kwargs):
        raise OperationalError('Error 111 connecting to redis:6379. Connection refused.')

    monkeypatch.setattr(send_welcome_email_task, 'delay', fail)


def test_a_mail_that_cannot_be_queued_is_reported_once(broker_down):
    queue_task(send_welcome_email_task, 'anna@example.com')

    (message,) = mail.outbox
    assert message.to == ['admin@example.com']
    assert 'send_welcome_email_task' in message.subject
    # The arguments can hold email addresses
    assert 'anna@example.com' not in message.subject + message.body


def test_queue_failures_count_against_the_same_limit(broker_down):
    for _ in range(9):
        logging.getLogger('django.request').error('Error')
    for _ in range(5):
        queue_task(send_welcome_email_task, 'anna@example.com')

    assert len(mail.outbox) == 10


def test_a_mail_server_that_stops_answering_does_not_hold_the_request(broker_down, settings):
    # Accepts the connection, then says nothing
    with socket.create_server(('127.0.0.1', 0)) as server:
        settings.EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
        settings.EMAIL_HOST, settings.EMAIL_PORT = server.getsockname()
        settings.EMAIL_TIMEOUT = 0.2
        started = time.monotonic()

        queue_task(send_welcome_email_task, 'anna@example.com')

    assert time.monotonic() - started < 5


def test_our_own_messages_are_printed_once():
    logger = logging.getLogger('project')

    assert logger.propagate
    assert logger.handlers == [mail_handler()]

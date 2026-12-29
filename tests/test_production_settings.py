import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

PRODUCTION_ENV_VARS = [
    'DJANGO_ALLOWED_HOSTS',
    'DJANGO_SECURE_HSTS_SECONDS',
    'DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS',
    'DJANGO_SECURE_HSTS_PRELOAD',
    'RENDER_EXTERNAL_HOSTNAME',
    'EMAIL_HOST',
    'EMAIL_PORT',
    'EMAIL_USE_TLS',
    'EMAIL_HOST_USER',
    'EMAIL_HOST_PASSWORD',
    'DEFAULT_FROM_EMAIL',
    'DJANGO_EMAIL_CONSOLE',
    'DJANGO_SITE_URL',
]

# A Fernet key: 32 bytes, base64
MFA_KEY = 'dGVzdC1vbmx5LW1mYS1lbmNyeXB0aW9uLWtleS0wMDE='
# 50 characters, as long as the shortest key production accepts
STRONG_KEY = 'test-only-k3y-9fQ2xLw7Zr4TbV8mNc1HdJ6sPgY0aEuRiOqX'


@pytest.fixture
def load_production(monkeypatch):
    """
    Import project.settings.production fresh with the given env vars.
    Console email is allowed unless a test sets DJANGO_EMAIL_CONSOLE itself,
    and DJANGO_SITE_URL and SECRET_KEY have valid values unless a test sets them.
    """

    def _load(**env):
        for name in PRODUCTION_ENV_VARS:
            monkeypatch.delenv(name, raising=False)
        env = {
            'DJANGO_EMAIL_CONSOLE': 'true',
            'DJANGO_SITE_URL': 'https://forum.example.com',
            'SECRET_KEY': STRONG_KEY,
            'DJANGO_MFA_ENCRYPTION_KEY': MFA_KEY,
            **env,
        }
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        sys.modules.pop('project.settings.production', None)
        return importlib.import_module('project.settings.production')

    yield _load
    sys.modules.pop('project.settings.production', None)


def test_allowed_hosts_from_env(load_production):
    production = load_production(
        DJANGO_ALLOWED_HOSTS='forum.example.com, www.forum.example.com'
    )

    assert production.ALLOWED_HOSTS == ['forum.example.com', 'www.forum.example.com']
    assert production.CSRF_TRUSTED_ORIGINS == [
        'https://forum.example.com',
        'https://www.forum.example.com',
    ]


def test_allowed_hosts_empty_without_env(load_production):
    production = load_production()

    assert production.ALLOWED_HOSTS == []
    assert production.CSRF_TRUSTED_ORIGINS == []


def test_no_render_or_heroku_hosts(load_production):
    production = load_production(RENDER_EXTERNAL_HOSTNAME='mysite.onrender.com')

    assert 'mysite.onrender.com' not in production.ALLOWED_HOSTS
    assert '.herokuapp.com' not in production.ALLOWED_HOSTS


def test_hsts_defaults(load_production):
    production = load_production()

    assert production.SECURE_HSTS_SECONDS == 3600
    assert production.SECURE_HSTS_INCLUDE_SUBDOMAINS is False
    assert production.SECURE_HSTS_PRELOAD is False


def test_hsts_from_env(load_production):
    production = load_production(
        DJANGO_SECURE_HSTS_SECONDS='31536000',
        DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS='true',
        DJANGO_SECURE_HSTS_PRELOAD='true',
    )

    assert production.SECURE_HSTS_SECONDS == 31536000
    assert production.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
    assert production.SECURE_HSTS_PRELOAD is True


def test_smtp_with_host_and_credentials(load_production):
    production = load_production(
        EMAIL_HOST='smtp.example.com',
        EMAIL_HOST_USER='forum@example.com',
        EMAIL_HOST_PASSWORD='smtp-token',
    )

    assert production.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'
    assert production.EMAIL_HOST == 'smtp.example.com'
    assert production.EMAIL_PORT == 587
    # A mail server that stops answering must not hold a request or a task for good
    assert production.EMAIL_TIMEOUT == 15
    assert production.EMAIL_USE_TLS is True
    assert production.EMAIL_HOST_USER == 'forum@example.com'
    assert production.EMAIL_HOST_PASSWORD == 'smtp-token'
    # Sender defaults to the SMTP login
    assert production.DEFAULT_FROM_EMAIL == 'forum@example.com'
    assert production.SERVER_EMAIL == 'forum@example.com'


def test_smtp_settings_from_env(load_production):
    production = load_production(
        EMAIL_HOST='smtp.example.com',
        EMAIL_PORT='2525',
        EMAIL_USE_TLS='false',
        EMAIL_HOST_USER='forum@example.com',
        EMAIL_HOST_PASSWORD='smtp-token',
        DEFAULT_FROM_EMAIL='noreply@example.com',
    )

    assert production.EMAIL_HOST == 'smtp.example.com'
    assert production.EMAIL_PORT == 2525
    assert production.EMAIL_USE_TLS is False
    assert production.DEFAULT_FROM_EMAIL == 'noreply@example.com'
    assert production.SERVER_EMAIL == 'noreply@example.com'


@pytest.mark.parametrize(
    'env',
    [
        {},
        {'EMAIL_HOST_USER': 'forum@example.com', 'EMAIL_HOST_PASSWORD': 'smtp-token'},
        {'EMAIL_HOST': 'smtp.example.com', 'EMAIL_HOST_USER': 'forum@example.com'},
    ],
)
def test_incomplete_smtp_settings_fail_at_startup(load_production, env):
    with pytest.raises(ImproperlyConfigured, match='EMAIL_'):
        load_production(DJANGO_EMAIL_CONSOLE='', **env)


def test_console_email_only_when_opted_in(load_production):
    production = load_production(DJANGO_EMAIL_CONSOLE='true')

    assert production.EMAIL_BACKEND == 'django.core.mail.backends.console.EmailBackend'


def test_smtp_wins_over_console_opt_in(load_production):
    production = load_production(
        DJANGO_EMAIL_CONSOLE='true',
        EMAIL_HOST='smtp.example.com',
        EMAIL_HOST_USER='forum@example.com',
        EMAIL_HOST_PASSWORD='smtp-token',
    )

    assert production.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'


def test_base_settings_load_in_production_without_sentry(monkeypatch):
    monkeypatch.setenv('ENVIRONMENT', 'production')
    monkeypatch.delenv('SENTRY_KEY', raising=False)
    monkeypatch.delenv('SENTRY_PROJECT', raising=False)
    original = sys.modules.pop('project.settings.base')
    try:
        base = importlib.import_module('project.settings.base')
        # Production uses the Celery worker, not eager tasks
        assert not hasattr(base, 'CELERY_TASK_ALWAYS_EAGER')
    finally:
        sys.modules['project.settings.base'] = original


@pytest.mark.parametrize(
    'value, expected',
    [
        ('https://forum.example.com', 'https://forum.example.com'),
        ('https://forum.example.com/', 'https://forum.example.com'),
        (' https://forum.example.com:8443 ', 'https://forum.example.com:8443'),
    ],
)
def test_site_url_from_env(load_production, value, expected):
    assert load_production(DJANGO_SITE_URL=value).SITE_URL == expected


@pytest.mark.parametrize(
    'value',
    ['', 'forum.example.com', 'http://forum.example.com', 'https://forum.example.com/forum', 'https://'],
    ids=['missing', 'no-scheme', 'http', 'with-path', 'no-host'],
)
def test_site_url_is_required_and_must_be_an_https_address(load_production, value):
    with pytest.raises(ImproperlyConfigured, match='DJANGO_SITE_URL'):
        load_production(DJANGO_SITE_URL=value)


def test_one_trusted_proxy_for_the_client_address(load_production):
    from project.settings import base

    production = load_production()

    # allauth's rate limits then count the visitor, not the reverse proxy
    assert production.ALLAUTH_TRUSTED_PROXY_COUNT == 1
    # Only behind the proxy: without one, a client could forge X-Forwarded-For
    assert not hasattr(base, 'ALLAUTH_TRUSTED_PROXY_COUNT')


def test_api_throttles_count_the_visitor_behind_the_proxy(load_production):
    from project.settings import base

    production = load_production()

    assert production.REST_FRAMEWORK['NUM_PROXIES'] == 1
    assert production.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] == base.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']
    # Without a proxy the header is whatever the client sends: ignore it
    assert base.REST_FRAMEWORK['NUM_PROXIES'] == 0


def test_strong_secret_key_is_accepted(load_production):
    assert len(STRONG_KEY) == 50

    assert load_production().SECRET_KEY == STRONG_KEY


@pytest.mark.parametrize(
    'key',
    [
        '',
        'change-me',
        STRONG_KEY[:49],
        'ab' * 30,
        'django-insecure-' + STRONG_KEY,
    ],
    ids=['empty', 'placeholder', 'too-short', 'few-characters', 'generated-insecure'],
)
def test_weak_secret_key_is_refused(load_production, key):
    with pytest.raises(ImproperlyConfigured, match='SECRET_KEY') as error:
        load_production(SECRET_KEY=key)

    # The message must not show the key
    assert key == '' or key not in str(error.value)


def test_no_cross_origin_callers_in_production(load_production):
    assert getattr(load_production(), 'CORS_ALLOWED_ORIGINS', []) == []


def test_development_allows_the_local_frontend():
    from project.settings import development

    assert 'http://localhost:3000' in development.CORS_ALLOWED_ORIGINS


def test_mfa_encryption_key_from_env(load_production):
    assert load_production().MFA_ENCRYPTION_KEY == MFA_KEY


@pytest.mark.parametrize('key', ['', 'not-a-key', MFA_KEY[:-5]], ids=['missing', 'not-base64-32', 'too-short'])
def test_production_needs_a_valid_mfa_encryption_key(load_production, key):
    with pytest.raises(ImproperlyConfigured, match='DJANGO_MFA_ENCRYPTION_KEY') as error:
        load_production(DJANGO_MFA_ENCRYPTION_KEY=key)

    assert key == '' or key not in str(error.value)


def test_mfa_encryption_key_is_derived_from_the_secret_key_outside_production(settings):
    """Development and tests need no key of their own."""
    from cryptography.fernet import Fernet

    assert Fernet(settings.MFA_ENCRYPTION_KEY)
    assert settings.MFA_ENCRYPTION_KEY != settings.SECRET_KEY

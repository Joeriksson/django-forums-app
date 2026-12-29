"""Changing an account's email addresses: the password first, a line in the log, a mail to the owner."""

import re
from smtplib import SMTPRecipientsRefused

import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from pytest_django.asserts import assertRedirects

User = get_user_model()
OWN = 'anna@example.com'
NEW = 'new@example.com'
PASSWORD = 'a-long-test-pass-123'

pytestmark = pytest.mark.django_db


@pytest.fixture
def anna(verify_email):
    return verify_email(User.objects.create_user(username='anna', email=OWN, password=PASSWORD))


@pytest.fixture
def as_anna(client, anna):
    client.force_login(anna)
    return client


def addresses(user):
    return set(EmailAddress.objects.filter(user=user).values_list('email', flat=True))


def add(client):
    return client.post(reverse('account_email'), {'action_add': '', 'email': NEW})


def give_password(client):
    return client.post(
        reverse('account_reauthenticate'), {'password': PASSWORD, 'next': reverse('account_email')}
    )


def events(security_log):
    return [line.split()[0] for line in security_log()]


def test_adding_an_address_asks_for_the_password_first(as_anna, anna, security_log):
    resp = add(as_anna)

    assert resp.status_code == 302
    assert resp.url.startswith(reverse('account_reauthenticate'))
    assert addresses(anna) == {OWN}
    assert 'email_added' not in events(security_log)

    give_password(as_anna)

    assert addresses(anna) == {OWN, NEW}


@pytest.mark.parametrize('action', ['action_remove', 'action_primary'])
def test_other_changes_ask_for_the_password_too(as_anna, anna, action):
    EmailAddress.objects.create(user=anna, email=NEW, verified=True)

    resp = as_anna.post(reverse('account_email'), {action: '', 'email': NEW})

    assert resp.url.startswith(reverse('account_reauthenticate'))
    assert addresses(anna) == {OWN, NEW}
    assert EmailAddress.objects.get_primary_email(anna) == OWN


def test_an_account_without_a_password_confirms_with_a_mailed_code(client, verify_email):
    user = verify_email(User.objects.create_user(username='bo', email=OWN))
    SocialAccount.objects.create(user=user, provider='github', uid='1')
    client.force_login(user)

    resp = add(client)
    client.post(resp.url, {'recipient': OWN})
    code_mail = mail.outbox[-1]
    assert code_mail.to == [OWN]
    code = re.search(r'^\s*([A-Z0-9]{3,}(?:-[A-Z0-9]{3,})?)\s*$', code_mail.body, re.M).group(1)
    client.post(
        reverse('account_confirm_reauthentication_code'),
        {'code': code, 'next': reverse('account_email')},
    )

    assert addresses(user) == {OWN, NEW}


def test_changes_are_logged_without_the_address(as_anna, anna, security_log):
    add(as_anna)
    give_password(as_anna)
    link = re.search(r'http://testserver(/accounts/confirm-email/\S+)', mail.outbox[-1].body)
    as_anna.post(link.group(1))
    as_anna.post(reverse('account_email'), {'action_remove': '', 'email': NEW})

    lines = [line for line in security_log() if line.startswith('email_')]
    assert [line.split()[:2] for line in lines] == [
        [event, f'user={anna.pk}'] for event in ('email_added', 'email_confirmed', 'email_removed')
    ]
    assert NEW not in ''.join(security_log())


def change_password(client):
    return client.post(
        reverse('account_change_password'),
        {'oldpassword': PASSWORD, 'password1': 'another-Passw0rd-xyz', 'password2': 'another-Passw0rd-xyz'},
    )


def test_the_owner_is_mailed_about_a_change(as_anna):
    change_password(as_anna)

    (message,) = mail.outbox
    assert message.to == [OWN]
    assert 'Your password has been changed' in message.body


def test_a_change_is_kept_when_the_mail_about_it_fails(as_anna, anna, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise SMTPRecipientsRefused({OWN: (550, b'no such user')})

    monkeypatch.setattr('django.core.mail.message.EmailMessage.send', fail)

    assert change_password(as_anna).status_code == 302

    anna.refresh_from_db()
    assert anna.check_password('another-Passw0rd-xyz')
    (error,) = [r for r in caplog.records if r.name == 'users.adapters']
    assert OWN not in caplog.text


def test_a_reset_for_an_unknown_address_sends_nothing_and_looks_the_same(client, anna):
    url, done = reverse('account_reset_password'), reverse('account_reset_password_done')

    assertRedirects(client.post(url, {'email': 'nobody@example.com'}), done)
    assert mail.outbox == []

    assertRedirects(client.post(url, {'email': OWN}), done)
    assert [message.to for message in mail.outbox] == [[OWN]]

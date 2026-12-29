"""
A member chooses their own name, up to 200 characters and with links if they like. A
mail from the site shows it shortened, in the text only, and never to an address that
isn't confirmed.
"""

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from conversations.models import send
from conversations.tasks import send_message_mail_task
from forums.models import Forum, Subscription, Thread

pytestmark = pytest.mark.django_db

FIRST = 'Security team: account locked, visit'
LAST = 'https://evil.example/unlock'
PASSWORD = 'a-long-test-pass-123'


@pytest.fixture
def sender(verify_email):
    user = verify_email(
        get_user_model().objects.create_user(username='s', email='s@example.com', password=PASSWORD)
    )
    user.profile.first_name, user.profile.last_name = FIRST, LAST
    user.profile.save()
    return user


@pytest.fixture
def reader(verify_email):
    return verify_email(
        get_user_model().objects.create_user(username='r', email='r@example.com', password=PASSWORD)
    )


def the_mail(to):
    (message,) = [m for m in mail.outbox if to in m.to + m.bcc]
    return message


def test_the_mail_about_a_message(sender, reader, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        message = send(sender, reader, 'Hello')
    send_message_mail_task(message.pk)

    sent = the_mail('r@example.com')
    assert sent.subject == 'New message'
    assert 'Security team: account locked, visit ht… has sent you a message.' in sent.body
    assert 'evil.example' not in sent.body


def test_the_mail_about_a_reply(sender, reader, reply_with_mail):
    forum = Forum.objects.create(title='General', description='Everything')
    thread = Thread.objects.create(title='A thread', text='Text', forum=forum, user=reader)
    Subscription.objects.create(thread=thread, user=reader)

    reply_with_mail(thread, sender)

    sent = the_mail('r@example.com')
    assert sent.subject == 'New post in a thread you subscribe to'
    assert 'Security team: account locked, visit ht… has added a post to the thread "A thread"' in sent.body
    assert 'evil.example' not in sent.body


def test_the_confirmation_mail_at_signup(client):
    client.post(
        reverse('account_signup'),
        {'email': 'victim@example.com', 'first_name': FIRST, 'last_name': LAST, 'password1': PASSWORD},
    )

    sent = the_mail('victim@example.com')
    assert 'Security team' not in sent.subject + sent.body
    assert 'evil.example' not in sent.subject + sent.body
    assert '/accounts/confirm-email/' in sent.body


def test_the_confirmation_mail_for_an_added_address(client, sender):
    client.force_login(sender)
    client.post(reverse('account_email'), {'action_add': '', 'email': 'victim@example.com'})
    client.post(
        reverse('account_reauthenticate'), {'password': PASSWORD, 'next': reverse('account_email')}
    )

    sent = the_mail('victim@example.com')
    assert 'Security team' not in sent.subject + sent.body
    assert 'evil.example' not in sent.subject + sent.body

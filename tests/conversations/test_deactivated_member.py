"""
After a member's account is deactivated, those who had a conversation with them can
still read, report and block; nobody can write to them. The mails: test_message_mail.py.
"""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from conversations.models import Block, Message, Report, send
from notifications.models import Notification

pytestmark = pytest.mark.django_db


def add_member(name):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.com', password='testpass123'
    )


@pytest.fixture
def anna():
    return add_member('anna')


@pytest.fixture
def as_anna(client, anna):
    client.force_login(anna)
    return client


@pytest.fixture
def gone(anna, django_capture_on_commit_callbacks):
    """A member who wrote to anna, and whose account was then deactivated."""
    bo = add_member('bo')
    with django_capture_on_commit_callbacks(execute=True):
        bo.message = send(bo, anna, 'Something nasty')
    bo.is_active = False
    bo.save()
    return bo


def url(name, member, **kwargs):
    return reverse(name, kwargs={'pk': member.pk, **kwargs})


def test_the_conversation_can_be_read_and_is_then_marked_read(as_anna, anna, gone):
    assert Notification.objects.get(user=anna).read is False

    resp = as_anna.get(url('conversation', gone))

    assertContains(resp, 'Something nasty')
    assert Notification.objects.get(user=anna).read is True


def test_the_page_has_a_line_instead_of_the_form(as_anna, gone):
    resp = as_anna.get(url('conversation', gone))

    assertContains(resp, "You can't send messages to this member.")
    assertNotContains(resp, '<textarea')


def test_nothing_can_be_sent(as_anna, gone):
    resp = as_anna.post(url('conversation', gone), {'text': 'Hello'})

    assert resp.status_code == 403
    assert Message.objects.count() == 1


def test_the_message_can_be_reported(as_anna, gone):
    report_url = url('message_report', gone, message_pk=gone.message.pk)
    assert as_anna.get(report_url).status_code == 200

    as_anna.post(report_url, {'note': ''})

    assert Report.objects.get().sender == gone


def test_the_member_can_be_blocked_and_unblocked(as_anna, anna, gone):
    conversation = url('conversation', gone)

    assertRedirects(as_anna.post(url('conversation_block', gone)), conversation)
    assert Block.objects.filter(blocker=anna, blocked=gone).exists()
    # Unblocking would not let them write to each other, so the page doesn't say so
    resp = as_anna.get(conversation)
    assertContains(resp, "You can't send messages to this member.")
    assertNotContains(resp, 'to write to each other again')
    assertContains(resp, url('conversation_unblock', gone))

    assertRedirects(as_anna.post(url('conversation_unblock', gone)), conversation)
    assert not Block.objects.exists()


def test_someone_without_a_conversation_with_them_finds_nothing(client, gone):
    client.force_login(add_member('cia'))

    assert client.get(url('conversation', gone)).status_code == 404
    assert client.post(url('conversation', gone), {'text': 'Hello'}).status_code == 404
    assert client.post(url('conversation_block', gone)).status_code == 404

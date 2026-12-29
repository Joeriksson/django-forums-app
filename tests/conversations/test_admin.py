"""The admin tells nobody who writes to whom, or who has blocked whom."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from conversations.models import Block, Conversation, Message, Report, send
from notifications.models import Notification

pytestmark = pytest.mark.django_db


def add_member(name):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.com', password='testpass123'
    )


@pytest.fixture
def anna():
    return add_member('annaberg')


@pytest.fixture
def bo(anna, django_capture_on_commit_callbacks):
    """A member who has written to anna, got an answer, been reported and blocked her."""
    bo = add_member('bolind')
    with django_capture_on_commit_callbacks(execute=True):
        message = send(bo, anna, 'Hello')
        send(anna, bo, 'Hello yourself')
    Report.of(message, anna)
    Block.objects.create(blocker=bo, blocked=anna)
    return bo


@pytest.fixture
def as_admin(client, add_totp):
    boss = get_user_model().objects.create_superuser(
        username='boss', email='boss@example.com', password='testpass123'
    )
    add_totp(boss)
    client.force_login(boss)
    return client


def test_the_page_for_deleting_a_member_does_not_name_the_others(as_admin, anna, bo):
    resp = as_admin.get(reverse('admin:users_customuser_delete', args=(anna.pk,)))

    # What goes with the account is listed all the same
    assertContains(resp, f'Conversation {Conversation.objects.get().pk}')
    assertNotContains(resp, 'bolind')
    assertNotContains(resp, 'blocks')


def test_message_notifications_are_not_in_the_admin(as_admin, anna, bo):
    row = Notification.objects.get(user=anna)

    listed = as_admin.get(reverse('admin:notifications_notification_changelist'))
    page = as_admin.get(reverse('admin:notifications_notification_change', args=(row.pk,)))

    assert listed.context['cl'].result_count == 0
    # The admin's answer for a row it doesn't find
    assert page.status_code == 302


def test_a_reply_notification_is_shown_without_the_message_fields(as_admin, anna):
    row = Notification.objects.create(user=anna)

    resp = as_admin.get(reverse('admin:notifications_notification_change', args=(row.pk,)))

    assert not {'kind', 'conversation', 'message'} & set(resp.context['adminform'].form.fields)


def test_no_member_is_named_when_one_of_these_is_shown_as_a_string(anna, bo):
    for model in (Conversation, Message, Block, Report, Notification):
        for shown in map(str, model.objects.all()):
            assert 'annaberg' not in shown and 'bolind' not in shown

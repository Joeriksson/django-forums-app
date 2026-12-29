"""
An image in a direct message is a link: loading it would tell the sender when it was
read, and from which address. The same goes for the moderators' page and the preview.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from pytest_django.asserts import assertContains, assertNotContains

from conversations.models import Report, send

pytestmark = pytest.mark.django_db

URL = 'https://elsewhere.example/p.png'
TEXT = f'Look: ![a cat]({URL})'
LINK = f'<a href="{URL}" rel="nofollow noopener noreferrer">a cat</a>'


def add_member(name):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.com', password='testpass123'
    )


@pytest.fixture
def anna():
    return add_member('anna')


@pytest.fixture
def message(anna):
    return send(add_member('bo'), anna, TEXT)


def test_in_the_conversation(client, anna, message):
    client.force_login(anna)

    resp = client.get(reverse('conversation', kwargs={'pk': message.sender_id}))

    assertContains(resp, LINK)
    assertNotContains(resp, f'src="{URL}"')


def test_on_the_reports_page(client, anna, message, add_totp):
    Report.of(message, anna)
    moderator = add_member('moderator')
    moderator.groups.add(Group.objects.get(name='Moderators'))
    add_totp(moderator)
    client.force_login(moderator)

    resp = client.get(reverse('reports'))

    assertContains(resp, LINK)
    assertNotContains(resp, f'src="{URL}"')


def test_the_preview_matches(client, anna, message):
    client.force_login(anna)
    preview = reverse('markdown_preview')

    page = client.get(reverse('conversation', kwargs={'pk': message.sender_id}))
    assertContains(page, f'data-preview-url="{preview}?images=no"')

    assertContains(client.post(f'{preview}?images=no', {'text': TEXT}), LINK)
    # In a thread images are shown
    assertContains(client.post(preview, {'text': TEXT}), f'<img src="{URL}"')

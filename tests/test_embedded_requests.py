"""A page of the site opened as an image, such as one in a post, is refused before any view runs."""

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from conversations.models import send
from forums.models import Forum, Post, Subscription, Thread
from notifications.models import Notification

pytestmark = pytest.mark.django_db

AS_IMAGE = {'Sec-Fetch-Dest': 'image'}


def add_member(name):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.com', password='x'
    )


@pytest.fixture
def anna():
    return add_member('anna')


@pytest.fixture
def bo():
    return add_member('bo')


@pytest.fixture
def as_anna(client, anna):
    client.force_login(anna)
    return client


def unread(user):
    return Notification.objects.filter(user=user, read=False).count()


def test_an_image_does_not_mark_messages_read(as_anna, anna, bo, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        send(bo, anna, 'Hello')
    url = reverse('conversation', args=[bo.pk])

    assert as_anna.get(url, headers=AS_IMAGE).status_code == 404
    assert unread(anna) == 1

    assert as_anna.get(url).status_code == 200
    assert unread(anna) == 0


def test_an_image_does_not_mark_a_thread_read(as_anna, anna, bo, django_capture_on_commit_callbacks):
    forum = Forum.objects.create(title='Forum')
    thread = Thread.objects.create(title='Thread', text='Text', forum=forum, user=bo)
    Subscription.objects.create(thread=thread, user=anna)
    with django_capture_on_commit_callbacks(execute=True):
        Post.objects.create(text='Reply', thread=thread, user=bo)
    url = reverse('thread_detail', args=[thread.pk])

    assert as_anna.get(url, headers=AS_IMAGE).status_code == 404
    assert unread(anna) == 1

    assert as_anna.get(url).status_code == 200
    assert unread(anna) == 0


def test_images_do_not_use_up_the_readers_searches(as_anna):
    for _ in range(25):
        assert as_anna.get('/search/?q=needle', headers=AS_IMAGE).status_code == 404

    assert as_anna.get('/search/?q=needle').status_code == 200


def test_an_image_leaves_no_line_in_the_security_log(as_anna, security_log):
    before = security_log()

    assert as_anna.get('/messages/reports/', headers=AS_IMAGE).status_code == 404

    assert security_log() == before


@pytest.mark.parametrize('destination', ['image', 'video', 'audio', 'iframe', 'embed', 'object'])
def test_embedded_requests_are_refused(client, django_assert_num_queries, destination):
    with django_assert_num_queries(0):
        resp = client.get('/', headers={'Sec-Fetch-Dest': destination})

    assert resp.status_code == 404
    # Or the browser might show it when the page itself is opened
    assert resp['Cache-Control'] == 'no-store'
    assert 'Content-Security-Policy' in resp


# script: the admin's pages load their translations from a view
@pytest.mark.parametrize('destination', ['document', 'empty', 'script'])
def test_pages_and_our_scripts_requests_go_through(client, destination):
    assert client.get('/', headers={'Sec-Fetch-Dest': destination}).status_code == 200


def test_static_files_are_served_before_the_check():
    middleware = settings.MIDDLEWARE

    static = middleware.index('whitenoise.middleware.WhiteNoiseMiddleware')
    assert middleware.index('project.middleware.EmbeddedRequestMiddleware') == static + 1

"""While Redis is down there is nothing to count with: members can go on without the limits."""

import logging

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django_redis.cache import RedisCache
from rest_framework.throttling import SimpleRateThrottle

from conversations.models import Message
from forums.models import Forum, Post, Thread

pytestmark = pytest.mark.django_db


@pytest.fixture
def member():
    return get_user_model().objects.create_user(username='m', email='m@example.com', password='x')


@pytest.fixture
def client(client, member, monkeypatch):
    client.force_login(member)
    # A port that nothing listens on
    monkeypatch.setattr(SimpleRateThrottle, 'cache', RedisCache('redis://127.0.0.1:1/0', {}))
    return client


@pytest.fixture
def thread(member):
    forum = Forum.objects.create(title='General', description='Everything')
    return Thread.objects.create(title='A thread', text='Text', forum=forum, user=member)


def test_a_thread_and_a_reply_are_saved(client, thread, caplog):
    new = client.post(
        reverse('thread_add', kwargs={'pk': thread.forum_id}), {'title': 'Another', 'text': 'Text'}
    )
    reply = client.post(reverse('post_add', kwargs={'pk': thread.pk}), {'text': 'A long reply'})

    assert (new.status_code, reply.status_code) == (302, 302)
    assert Thread.objects.filter(title='Another').exists()
    assert Post.objects.get().text == 'A long reply'
    errors = [r for r in caplog.records if r.name == 'forums.throttling' and r.levelno == logging.ERROR]
    assert len(errors) == 2


def test_a_message_is_sent(client, caplog):
    other = get_user_model().objects.create_user(username='o', email='o@example.com', password='x')

    resp = client.post(reverse('conversation', kwargs={'pk': other.pk}), {'text': 'Hello'})

    assert resp.status_code == 302
    assert Message.objects.get().text == 'Hello'
    # Each check that couldn't be made: asked whether a new conversation is allowed, the
    # message counted, the conversation counted
    assert len([r for r in caplog.records if r.name == 'forums.throttling']) == 3


def test_searching_and_the_preview_work(client, thread):
    assert client.get(reverse('search_results'), {'q': 'thread'}).status_code == 200
    assert client.get(reverse('conversation_new'), {'q': 'anna'}).status_code == 200
    assert client.post(reverse('markdown_preview'), {'text': '*Hi*'}).status_code == 200

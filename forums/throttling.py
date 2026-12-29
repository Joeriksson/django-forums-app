"""
How fast a user may create threads and posts, send direct messages, search, and
preview Markdown.

Every post in a thread with subscribers sends them a mail, so a flood of posts is
also a flood of mail. The website and the API share the counters: they are DRF
throttles, which the web views use through `posting_allowed`.
"""

import logging

from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError
from rest_framework.throttling import UserRateThrottle

logger = logging.getLogger(__name__)


class PostingBurstThrottle(UserRateThrottle):
    scope = 'posting_burst'


class PostingHourThrottle(UserRateThrottle):
    scope = 'posting_hour'


class SearchThrottle(UserRateThrottle):
    # Per user, or per address for visitors: search scans every thread and post
    scope = 'search'


class PreviewThrottle(UserRateThrottle):
    scope = 'preview'


class MemberSearchThrottle(UserRateThrottle):
    # Who to write to (conversations/views.py): it searches while a name is typed, so
    # more often than the search page; still too few to list the members
    scope = 'member_search'


class MessageBurstThrottle(UserRateThrottle):
    scope = 'message_burst'


class MessageHourThrottle(UserRateThrottle):
    scope = 'message_hour'


class NewConversationThrottle(UserRateThrottle):
    # The first message to a member: each one is mailed, so nobody writes to everyone in a day
    scope = 'new_conversation'


POSTING_THROTTLES = (PostingBurstThrottle, PostingHourThrottle)
# Direct messages (conversations/views.py) have their own count
MESSAGE_THROTTLES = (MessageBurstThrottle, MessageHourThrottle)


def allowed(request, *throttles):
    """
    Count the request against each throttle; False when that is over a limit. While Redis
    is down nothing can be counted: the member's request is let through, since refusing it
    would lose the text. The login limits (allauth) do stay closed.
    """
    try:
        # Every throttle gets to count, as in DRF's own check
        return all([throttle().allow_request(request, None) for throttle in throttles])
    except (ConnectionInterrupted, RedisError):
        logger.exception('Redis cannot be reached: a request was let through without its limit')
        return True


def over_limit(request, throttle_class):
    """Whether one more would be refused, without counting this one."""
    throttle = throttle_class()
    # Called for a request within the limit, to save it
    throttle.throttle_success = lambda: True
    try:
        return not throttle.allow_request(request, None)
    except (ConnectionInterrupted, RedisError):
        logger.exception('Redis cannot be reached: a limit was not checked')
        return False


def posting_allowed(request):
    """Count one new thread or post for the user; False when that is over a limit."""
    return allowed(request, *POSTING_THROTTLES)

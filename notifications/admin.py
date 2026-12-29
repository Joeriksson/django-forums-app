from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """
    Notifications about replies. Those about direct messages are left out: they would
    show who writes to whom, which is between the two members.
    """

    search_fields = ('user__username',)
    list_display = ('user', 'thread', 'count', 'read', 'updated')
    list_filter = ('read',)
    raw_id_fields = ('user', 'thread', 'post')
    exclude = ('kind', 'conversation', 'message')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(kind=Notification.Kind.REPLY)

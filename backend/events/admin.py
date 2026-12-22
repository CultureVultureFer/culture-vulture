from django.contrib import admin
from events.models import Event
from events.models import Comment

class EventAdmin(admin.ModelAdmin):
    pass

admin.site.register([Event, Comment])

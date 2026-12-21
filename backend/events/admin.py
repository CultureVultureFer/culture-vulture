from django.contrib import admin
from events.models import Event
from events.models import Comments

class EventAdmin(admin.ModelAdmin):
    pass

admin.site.register([Event, Comments])

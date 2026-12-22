from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator

class Category(models.Model):
    category_name = models.CharField(max_length=200)
    def __str__(self):
        return self.category_name

class Event(models.Model):
    event_id = models.BigAutoField(primary_key=True)
    ticketmaster_id = models.CharField(max_length=100,
                                        null=True,
                                        unique=True
                                        )
    event_name = models.CharField(max_length=250)
    event_description = models.CharField(null=True, max_length=2000, blank=True)
    organizer = models.ForeignKey("accounts.User", on_delete=models.RESTRICT, null = True, blank = True)
    start = models.DateTimeField(null=True, blank=True)
    end = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=250, null=True, blank=True)
    latitude = models.CharField(null=True, blank=True, max_length=50)
    longitude = models.CharField(null=True, blank=True, max_length=50)
    entry_price = models.DecimalField(null=True, blank=True, max_digits=8, decimal_places=2)
    price_currency = models.CharField(null=True, blank=True, max_length=30)

    categories = models.ManyToManyField(
        Category,
        through="Event_Categorie",
        related_name="events"
    )

    def __str__(self):
        return self.event_name
class UpdateTracker(models.Model):
    update_period = models.DurationField(null=True, blank=True)
    next_update_datetime = models.DateTimeField(null=True, blank=True)
    upper_bound = models.DateTimeField(null=True, blank=True)
    lower_bound = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Next update at {self.next_update_datetime}, period of {self.update_period}"

class Comment(models.Model):
    # CASCADE: deleting an event (F-004) also deletes its comments.
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    user = models.ForeignKey("accounts.User", on_delete=models.RESTRICT)
    time = models.DateTimeField()
    rating = models.IntegerField(validators=[
            MinValueValidator(1),
            MaxValueValidator(5),

    ])
    comment_text = models.CharField(max_length=2000, null=True, blank=True)
    def __str__(self):
        return f"Comment by {self.user} on {self.event}"  
class Event_Categorie(models.Model):
    # CASCADE: with RESTRICT an event that has a category could never be deleted (F-004).
    # The category side stays RESTRICT, so a category in use cannot be deleted.
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    category = models.ForeignKey(Category, on_delete=models.RESTRICT)
    def __str__(self):
        return f"Event {self.event} with Category {self.category}"
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "category"]
                ,name = "unique_event_category"
            )
        ]

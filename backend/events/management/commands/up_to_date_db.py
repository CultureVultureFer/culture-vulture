from django.core.management.base import BaseCommand
from events.ticketmaster.ticketmaster import run_database_update_checks
from datetime import datetime, timedelta, timezone
from events.models import UpdateTracker
import httpx
import json
from django.conf import settings
from pathlib import Path


class Command(BaseCommand):
    def handle(self, *args, **kwargs):
        data_path = Path(settings.BASE_DIR) / "events" / "data" / "updates.json"

        with open(data_path, "r") as f:
            updates = json.load(f)

        now = datetime.now(timezone.utc)

        for update in updates:
            period = timedelta(minutes = update["update_period"])
            next_update_datetime = now if update["set_at_init"] else now + timedelta(minutes = update["update_period"]) 
            upper_bound = timedelta(days = update["upper_bound"]) if update["upper_bound"] is not None else None
            lower_bound = timedelta(days=update["lower_bound"]) 



            UpdateTracker.objects.update_or_create(
                update_period = period,
                defaults = {
                    "next_update_datetime": next_update_datetime,
                    "upper_bound_duration": upper_bound,
                    "lower_bound_duration": lower_bound,
                }
            )
        run_database_update_checks()
import os
import httpx
from dotenv import load_dotenv
from datetime import timedelta
from django.utils import timezone
from events.models import Event, UpdateTracker
from events.ticketmaster.helpers import process_one_event

load_dotenv()
API_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
MAX_PAGE_SIZE = 200
MAX_SIZE = 1000

def fetch_events(size: int, city: str, startDateTime:str, endDateTime:str, page: int):
    # Do not call directly
    key = os.getenv("TICKETMASTER_API_KEY")
    params = {
        "apikey": key,
        "countryCode": "DE",
        "city": city,
        "size": size,
        "startDateTime": startDateTime,
        "endDateTime": endDateTime,
        "page": page
    }

    res = httpx.get(API_URL, params=params, timeout=10.0)

    res.raise_for_status()

    data = res.json()
    events = data.get("_embedded", {}).get("events", [])
    total_pages = int(data.get("page", {}).get("totalPages"))
    return events, total_pages

def update_or_add_tm_events(startDateTime, endDateTime, page: int, event_count:int = MAX_PAGE_SIZE, city: str = ""):

    event_count = MAX_PAGE_SIZE if event_count > MAX_PAGE_SIZE else event_count
    
    events, total_pages = fetch_events(size=event_count, city = city, startDateTime=startDateTime, endDateTime=endDateTime, page = page)

    total_events_recieved = len(events)
    created = 0
    updated = 0
    
    for event in events:
        data = process_one_event(event)

        tm_id = data.pop("ticketmaster_id")
        _, created_bool = Event.objects.update_or_create(
            ticketmaster_id=tm_id,
            defaults=data
        )

        if created_bool:
            created += 1
        else:
            updated += 1


    report = {
        "totalEvents": total_events_recieved,
        "totalPages": total_pages,
        "created": created,
        "updated": updated
    }
    return report

def run_database_update_checks():
    now = timezone.now()

    update_checks = UpdateTracker.objects.all().order_by("update_period")

    for update in update_checks:
        if update.next_update_datetime < now:
            check_one_update(update)
            return


def check_one_update(update):
    now = timezone.now()

    if update.next_update_datetime > now:
        return
    print(f"Executing Update {update.update_period}")
    for page_number in range(int(MAX_SIZE / MAX_PAGE_SIZE)):
        try:
            start_datetime_search = (now + update.lower_bound_duration).strftime("%Y-%m-%dT%H:%M:%SZ")
            end_datetime_search = (now + update.upper_bound_duration).strftime("%Y-%m-%dT%H:%M:%SZ") if update.upper_bound_duration else None
            total_pages = update_or_add_tm_events(startDateTime=start_datetime_search, endDateTime=end_datetime_search, page=page_number)["totalPages"]

            if total_pages == page_number + 1:
                update.next_update_datetime = now + update.update_period
                update.save()
                return

        except httpx.HTTPError:
            print("Ticketmaster API error")
            return

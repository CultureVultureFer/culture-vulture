import os
import httpx
from dotenv import load_dotenv
from datetime import timedelta
from django.db import connection
from django.utils import timezone
from events.models import Event, UpdateTracker
from events.ticketmaster.helpers import process_one_event
from concurrent.futures import ThreadPoolExecutor
import threading
from rest_framework.pagination import PageNumberPagination

load_dotenv()
API_URL = "https://app.ticketmaster.com/discovery/v2/events.json"
MAX_PAGE_SIZE = 200
MAX_SIZE = 1000
check_lock = threading.Lock()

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
    total_pages = int(data.get("page", {}).get("totalPages") or 0)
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

def _run_checks_worker():
    try:
        run_database_update_checks()
    finally:
        connection.close()
        check_lock.release()


def database_update_checks_par():
    if check_lock.acquire(blocking=False):
        try:
            thread = threading.Thread(
                target=_run_checks_worker,
                daemon=False
            )
            thread.start()
        except Exception:
            check_lock.release()
            raise


def check_one_update(update):
    now = timezone.now()

    if update.next_update_datetime > now:
        return
    print(f"Executing Update {update.update_period}")

    start_datetime_search = (now + update.lower_bound_duration).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_datetime_search = (now + update.upper_bound_duration).strftime("%Y-%m-%dT%H:%M:%SZ") if update.upper_bound_duration else None
    try:
        report = update_or_add_tm_events(startDateTime=start_datetime_search, endDateTime=end_datetime_search, page=0)
        total_pages = report["totalPages"]
        if total_pages <= 1:
            update.next_update_datetime = now + update.update_period
            update.save()
            return

        with ThreadPoolExecutor(max_workers= (total_pages - 1)) as executor:
            for page in range(1, total_pages):
                executor.submit(update_or_add_tm_events, 
                                startDateTime=start_datetime_search,
                                endDateTime=end_datetime_search,
                                page = page)
                
        update.next_update_datetime = now + update.update_period
        update.save()

    except httpx.HTTPError:
        print("Ticketmaster API error")
        return

class EventPagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"

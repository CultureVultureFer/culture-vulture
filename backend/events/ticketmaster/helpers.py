from events.models import Event
from django.utils.dateparse import parse_datetime

def process_one_event(event):
    ticketmaster_id = event.get("id")
    event_name = event.get("name")
    event_description = event.get("info")

    dates = event.get("dates", {}) or {}
    start_object = dates.get("start", {}) or {}
    end_object = dates.get("end", {}) or {}

    start = start_object.get("dateTime")
    end = end_object.get("dateTime")

    start = parse_datetime(start) if start else None
    end = parse_datetime(end) if end else None

    embedded_data = event.get("_embedded", {}) or {}
    venues = embedded_data.get("venues", []) or []
    venue = venues[0] if venues else None
    place = event.get("place", {}) or {}
    
    origin = venue or place or {}

    address = origin.get("address", {}) or {}
    city = origin.get("city", {}) or {}
    place_name = origin.get("name")
    line1 = address.get("line1") 
    city_name = city.get("name") 

    parts_tmp = [place_name, line1, city_name]
    parts = filter(None, parts_tmp)
    
    location = ", ".join(parts) if parts else None
    coordinates = origin.get("location", {}) or {}

    latitude = coordinates.get("latitude")
    longitude = coordinates.get("longitude")

    latitude = str(latitude) if latitude is not None else None
    longitude = str(longitude) if longitude is not None else None

    price_range = event.get("priceRanges", []) or []
    price_range_obj = price_range[0] if price_range else None
    entry_price = price_range_obj.get("min") if price_range_obj else None

    currency = price_range_obj.get("currency") if price_range_obj else None

    return {
        "ticketmaster_id": ticketmaster_id,
        "event_name": event_name,
        "event_description": event_description,
        "organizer": None,
        "start": start,
        "end": end,
        "location": location,
        "latitude": latitude,
        "longitude": longitude,
        "entry_price": entry_price,
        "price_currency": currency,
    }

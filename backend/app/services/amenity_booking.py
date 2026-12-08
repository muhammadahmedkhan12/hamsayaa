"""Slot selection for bookable facilities with a daily opening window."""
import re
from datetime import date, datetime, time, timedelta, timezone

from app.db.supabase import db_service
from app.services.whatsapp_choices import choices, selection_id

PAKISTAN_TIME = timezone(timedelta(hours=5))
SLOT_LENGTH = timedelta(hours=1)
OFFLINE = "Amenity booking is temporarily unavailable. Please contact the society office."


def _hours(facility):
    match = re.fullmatch(r"([0-2][0-9]:[0-5][0-9])\s*[-–]\s*([0-2][0-9]:[0-5][0-9])(?:\s+Daily)?",
                         facility.get("timings") or "", flags=re.IGNORECASE)
    if not match or not (facility.get("capacity") or 0) > 0 or any(hour >= "24:00" for hour in match.groups()):
        return None
    opening, closing = map(time.fromisoformat, match.groups())
    return (opening, closing) if opening < closing else None


def _facilities(resident, facility_id=None):
    query = db_service.client.table("amenities").select("id,name,timings,capacity").eq(
        "society_id", resident["society_id"]
    ).eq("is_bookable", True)
    if facility_id:
        query = query.eq("id", facility_id)
    rows = query.order("name").order("id").execute().data or []
    return [row for row in rows if _hours(row)]


def amenities_menu(resident, page=0):
    if not db_service.client:
        return {"reply_text": OFFLINE}
    facilities = _facilities(resident)
    if not facilities:
        return {"reply_text": "There are no facilities accepting online reservations. Please contact the society office."}
    start = page * 8
    options = [
        (selection_id(resident["id"], "amenity_days", facility["id"]), facility["name"], facility["timings"])
        for facility in facilities[start:start + 8]
    ]
    if page:
        options.append((selection_id(resident["id"], "amenities", page - 1), "Previous page"))
    if start + 8 < len(facilities):
        options.append((selection_id(resident["id"], "amenities", page + 1), "Next page"))
    if len(options) < 10:
        options.append((selection_id(resident["id"], "amenity_bookings"), "My reservations"))
    return choices("Choose a facility to reserve.", options, title="Choose facility",
                   fallback="Interactive booking could not open. Please contact the society office for a reservation.")


def amenity_selection(resident, action, args):
    if not db_service.client:
        return {"reply_text": OFFLINE}
    facilities = _facilities(resident, args[0])
    if not facilities:
        return {"reply_text": "This facility is no longer available for WhatsApp reservations."}
    facility = facilities[0]
    resident_id = resident["id"]
    now = datetime.now(PAKISTAN_TIME)
    if action == "amenity_days":
        days = [now.date() + timedelta(days=offset) for offset in range(7)]
        return choices(f"Choose a date for {facility['name']}.", [
            (selection_id(resident_id, "amenity_slots", facility["id"], day.isoformat(), 0), f"{day:%a, %d %b}")
            for day in days
        ], title="Choose date", fallback=OFFLINE)

    if action == "amenity_slots":
        day, page = date.fromisoformat(args[1]), int(args[2])
        if not now.date() <= day <= now.date() + timedelta(days=6):
            return amenity_selection(resident, "amenity_days", args)
        opening, closing = _hours(facility)
        start = datetime.combine(day, opening, PAKISTAN_TIME)
        end = datetime.combine(day, closing, PAKISTAN_TIME)
        bookings = db_service.client.table("amenity_bookings").select("start_time,end_time,party_size").eq(
            "society_id", resident["society_id"]
        ).eq("amenity_id", facility["id"]).in_("status", ["pending", "confirmed"]).lt(
            "start_time", end.isoformat()
        ).gt("end_time", start.isoformat()).execute().data or []
        booked = [(datetime.fromisoformat(row["start_time"]), datetime.fromisoformat(row["end_time"]), row["party_size"]) for row in bookings]
        slots = [start + offset * SLOT_LENGTH for offset in range((end - start) // SLOT_LENGTH)]
        slots = [slot for slot in slots if slot > now and sum(
            size for booked_start, booked_end, size in booked if booked_start < slot + SLOT_LENGTH and booked_end > slot
        ) < facility["capacity"]]
        options = [
            (selection_id(resident_id, "amenity_party", facility["id"], int(slot.timestamp())),
             f"{slot:%I:%M %p}")
            for slot in slots[page * 8:page * 8 + 8]
        ]
        if page:
            options.append((selection_id(resident_id, "amenity_slots", facility["id"], day.isoformat(), page - 1), "Previous page"))
        if (page + 1) * 8 < len(slots):
            options.append((selection_id(resident_id, "amenity_slots", facility["id"], day.isoformat(), page + 1), "Next page"))
        options.append((selection_id(resident_id, "amenity_days", facility["id"]), "Choose another date"))
        body = f"Choose a one-hour slot for {day:%d %b} (Pakistan time)." if slots else "There are no available slots on this date."
        return choices(body, options, title="Choose time", fallback=OFFLINE)

    slot = datetime.fromtimestamp(int(args[1]), PAKISTAN_TIME)
    if action == "amenity_party":
        return choices(f"How many people are coming to {facility['name']}?", [
            (selection_id(resident_id, "amenity_confirm", facility["id"], args[1], count),
             f"{count} {'person' if count == 1 else 'people'}")
            for count in range(1, min(8, facility["capacity"]) + 1)
        ], title="Choose party size", fallback=OFFLINE)
    party_size = int(args[2])
    if action == "amenity_confirm":
        return choices(f"Reserve {facility['name']} on {slot:%d %b, %I:%M %p} PKT for one hour for {party_size}?", [
            (selection_id(resident_id, "amenity_reserve", facility["id"], args[1], party_size), "Confirm booking"),
            (selection_id(resident_id, "amenity_days", facility["id"]), "Choose another time"),
        ], fallback=OFFLINE)
    booking = db_service.client.rpc("reserve_whatsapp_amenity", {
        "p_society": resident["society_id"], "p_resident": resident_id, "p_amenity": facility["id"],
        "p_start": slot.isoformat(), "p_party_size": party_size,
    }).execute().data
    if not booking:
        return choices("This slot could not be reserved. There may be too few spaces or an existing household booking.", [
            (selection_id(resident_id, "amenity_days", facility["id"]), "Choose another time")
        ], fallback=OFFLINE)
    return {"reply_text": f"Booking confirmed for *{facility['name']}* on {slot:%d %b, %I:%M %p} PKT for one hour, for {party_size}."}


def resident_reservations(resident, action, args):
    now = datetime.now(timezone.utc).isoformat()
    if action == "amenity_cancel":
        rows = db_service.client.table("amenity_bookings").update({"status": "cancelled"}).eq(
            "resident_id", resident["id"]
        ).eq("society_id", resident["society_id"]).eq("id", args[0]).eq(
            "status", "confirmed"
        ).gt("start_time", now).execute().data
        return {"reply_text": "Reservation cancelled." if rows else "This reservation is no longer available to cancel."}
    rows = db_service.client.table("amenity_bookings").select("id,start_time,party_size,amenities(name)").eq(
        "resident_id", resident["id"]
    ).eq("society_id", resident["society_id"]).eq("status", "confirmed").gt(
        "start_time", now
    ).order("start_time").limit(10).execute().data or []
    if action == "amenity_details":
        booking = next((row for row in rows if row["id"] == args[0]), None)
        if not booking:
            return {"reply_text": "This reservation is no longer available."}
        return choices(f"{booking['amenities']['name']} · {_slot_display(booking)} · {booking['party_size']} people", [
            (selection_id(resident["id"], "amenity_cancel", booking["id"]), "Cancel reservation")
        ], fallback=OFFLINE)
    return choices("Your upcoming amenity reservations." if rows else "You have no upcoming reservations.", [
        (selection_id(resident["id"], "amenity_details", row["id"]), row["amenities"]["name"], _slot_display(row))
        for row in rows
    ], title="View reservations", use_list=True,
        fallback="\n".join(f"{row['amenities']['name']} · {_slot_display(row)}" for row in rows))


def _slot_display(row):
    return f"{datetime.fromisoformat(row['start_time']).astimezone(PAKISTAN_TIME):%d %b, %I:%M %p} PKT"

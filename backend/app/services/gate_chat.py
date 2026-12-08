"""A resident-bound, expiring gate-pass conversation using buttons and lists."""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from unicodedata import category
from uuid import uuid4

from app.services.visitor_access import ChatVisitorDetails, issue_pass, normalize_plate
from app.services.whatsapp_choices import choices, selection_id

logger = logging.getLogger(__name__)
DETAILS_PROMPT = (
    "Send all visitor details in one message. Use only the last 4 CNIC digits. "
    "Enter the vehicle registration or Walk-in. Validity starts now (1 hour to 7 days).\n\n"
    "Name: Ali Khan\nCNIC: 1234\nVehicle registration or walk-in: ABC-123\nValidity: 2 days"
)
DETAIL_LABELS = {
    "name": "name", "cnic": "cnic", "cnic last 4": "cnic",
    "vehicle registration or walk-in": "arrival", "vehicle registration": "arrival",
    "arrival": "arrival", "plate": "arrival", "validity": "validity",
}
EXPIRED = "This visitor pass selection has expired or changed. Ask for a visitor pass to start again."
UNAVAILABLE = "Visitor passes are temporarily unavailable. Please contact the society office."
UPDATE_DRAFT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return 0 end
if ARGV[2] == '' then return redis.call('DEL', KEYS[1]) end
redis.call('SET', KEYS[1], ARGV[2], 'EX', 900)
return 1
"""


def gate_menu(resident):
    return choices("Would you like to request a visitor pass?", [
        (selection_id(resident["id"], "gate_start"), "Request a pass"),
    ], fallback="Reply *Request a pass* to get started.")


def _key(resident):
    return f"gate_chat:{resident['society_id']}:{resident['id']}"


def _duration(hours):
    if hours < 24 or hours % 24:
        return f"{hours} {'hour' if hours == 1 else 'hours'}"
    days = hours // 24
    return f"{days} {'day' if days == 1 else 'days'}"


def _parse_details(message):
    parts = [part.strip() for part in re.split(r"[\n;]", message) if part.strip()]
    if len(parts) != 4:
        raise ValueError("Include name, last 4 CNIC digits, vehicle registration or walk-in, and validity.")
    if any(":" in part for part in parts):
        fields = {}
        for part in parts:
            label, _, value = part.partition(":")
            key = DETAIL_LABELS.get(label.strip().casefold())
            if key is None or key in fields:
                raise ValueError("Use the four labels in the example.")
            fields[key] = value.strip()
        name, cnic, arrival, validity = (fields[key] for key in ("name", "cnic", "arrival", "validity"))
    else:
        name, cnic, arrival, validity = parts
    if not (2 <= len(name) <= 100 and any(char.isalpha() for char in name)
            and all(char.isalpha() or category(char).startswith("M") or char in " .'’-" for char in name)):
        raise ValueError("Enter the visitor's full name.")
    if not re.fullmatch(r"[0-9]{4}", cnic):
        raise ValueError("Enter only the last 4 CNIC digits.")
    plate = None
    if arrival.casefold() not in {"walk-in", "walk in"}:
        plate = normalize_plate(arrival)
        if re.fullmatch(r"[0-9]{13}", re.sub(r"[ -]", "", plate)):
            raise ValueError("Enter a vehicle registration or Walk-in.")
    amount = re.fullmatch(r"([0-9]{1,3})\s*(hour|hours|day|days|h|d)", validity.casefold())
    if not amount:
        raise ValueError("Enter validity in hours or days, for example 2 days.")
    hours = int(amount[1]) * (24 if amount[2].startswith("d") else 1)
    if not 1 <= hours <= 168:
        raise ValueError("Choose a validity between 1 hour and 7 days.")
    return {"visitor_name": name, "cnic_last4": cnic, "vehicle_plate": plate, "validity_hours": hours}


def _prompt(resident, draft, error=None):
    def option(action, title, *args):
        return selection_id(resident["id"], action, draft["id"], *args), title

    cancel = option("gate_cancel", "Cancel request")
    if draft["stage"] != "confirm" or error:
        body = f"{error}\n\n{DETAILS_PROMPT}" if error else DETAILS_PROMPT
        return choices(body, [cancel], fallback=body + "\nReply *Cancel* to stop.")
    body = (
        f"Confirm a visitor pass for *{draft['visitor_name']}* (CNIC ending in *{draft['cnic_last4']}*).\n"
        f"Vehicle registration or walk-in: {draft['vehicle_plate'] or 'Walk-in'}\nValidity: {_duration(draft['validity_hours'])}\n"
        "To make a correction, resend all four details in one message."
    )
    return choices(body, [option("gate_confirm", "Confirm pass"), cancel],
                   fallback=body + "\nReply *Confirm pass* or *Cancel*.")


def _advance(redis, resident, raw, draft, *, stage, **fields):
    revised = {**draft, **fields, "stage": stage}
    if not redis.eval(UPDATE_DRAFT, keys=[_key(resident)], args=[raw, json.dumps(revised)]):
        return {"reply_text": EXPIRED}
    return _prompt(resident, revised)


def gate_selection(redis, resident, action, args, *, raw=None):
    if not redis:
        return {"reply_text": UNAVAILABLE}
    key = _key(resident)
    if action == "gate_start":
        draft = {"id": uuid4().hex, "stage": "details"}
        if redis.set(key, json.dumps(draft), ex=900, nx=True):
            return _prompt(resident, draft)
        current = redis.get(key)
        return _prompt(resident, json.loads(current)) if current else {"reply_text": EXPIRED}

    raw = raw or redis.get(key)
    draft = json.loads(raw) if raw else None
    if not draft or draft["id"] != args[0]:
        return {"reply_text": EXPIRED}
    stage = draft["stage"]
    if action == "gate_cancel" or (action == "gate_confirm" and stage == "confirm"):
        if not redis.eval(UPDATE_DRAFT, keys=[key], args=[raw, ""]):
            return {"reply_text": EXPIRED}
        if action == "gate_cancel":
            return {"reply_text": "Visitor pass request cancelled."}
        return _issue(resident, draft)
    return _prompt(resident, draft)


def gate_text(redis, resident, message):
    if not redis or not resident or not resident.get("id") or not resident.get("society_id"):
        return None
    value = message.strip()
    command = value.casefold()
    if command == "request a pass":
        return gate_selection(redis, resident, "gate_start", [])
    raw = redis.get(_key(resident))
    if not raw:
        return None
    draft = json.loads(raw)
    if command in {"cancel", "cancel request"}:
        return gate_selection(redis, resident, "gate_cancel", [draft["id"]], raw=raw)
    if draft["stage"] == "confirm" and command == "confirm pass":
        return gate_selection(redis, resident, "gate_confirm", [draft["id"]], raw=raw)
    try:
        details = _parse_details(value)
    except ValueError as exc:
        return _prompt(resident, draft, error=str(exc))
    return _advance(redis, resident, raw, draft, stage="confirm", id=uuid4().hex, **details)


def _issue(resident, draft):
    try:
        details = ChatVisitorDetails(
            visitor_name=draft["visitor_name"], visitor_cnic="Ending " + draft["cnic_last4"],
            vehicle_plate=draft["vehicle_plate"], validity_hours=draft["validity_hours"],
        )
        created = issue_pass(resident, details)
    except Exception:
        logger.exception("Could not issue WhatsApp visitor pass")
        return {"reply_text": "I couldn't issue the pass. Please start a new request to retry."}
    expiry = datetime.fromisoformat(created["valid_until"]).astimezone(timezone(timedelta(hours=5)))
    code = created["pass_code"]
    return {
        "status": "success", "intent": "visitor_pass", "pass_code": code,
        "reply_text": (
            f"*Visitor pass issued for {details.visitor_name}*\n"
            f"Gate code: *{code}*\nVehicle: {details.vehicle_plate or 'Walk-in'}\n"
            f"Valid until {expiry:%d %b %Y, %I:%M %p} PKT.\n\n"
            "Share the code with your visitor and ask them to bring their physical ID."
        ),
    }

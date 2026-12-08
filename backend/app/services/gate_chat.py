"""A resident-bound, expiring gate-pass conversation using buttons and lists."""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.services.visitor_access import ChatVisitorDetails, issue_pass, normalize_plate
from app.services.whatsapp_choices import choices, selection_id

logger = logging.getLogger(__name__)
DURATIONS = (1, 2, 4, 8, 12, 24, 48, 72, 168)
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
    if hours < 24:
        return f"{hours} {'hour' if hours == 1 else 'hours'}"
    days = hours // 24
    return f"{days} {'day' if days == 1 else 'days'}"


def _prompt(resident, draft):
    def option(action, title, *args):
        return selection_id(resident["id"], action, draft["id"], *args), title

    cancel = option("gate_cancel", "Cancel request")
    stage = draft["stage"]
    if stage == "name":
        return choices("Type the visitor's full name.", [cancel], fallback="Type the visitor's full name, or reply *Cancel*.")
    if stage == "cnic":
        body = "Type only the last 4 digits of the visitor's CNIC. Ask your visitor to bring the original ID."
        return choices(body, [cancel], fallback=body + " Reply *Cancel* to stop.")
    if stage == "arrival":
        return choices("How will the visitor arrive?", [
            option("gate_arrival", "Walk-in", "walk_in"),
            option("gate_arrival", "By vehicle", "vehicle"), cancel,
        ], fallback="Reply *Walk-in* or *By vehicle*, or reply *Cancel*.")
    if stage == "plate":
        body = "Type the vehicle registration, for example ABC-123."
        return choices(body, [cancel], fallback=body + " Reply *Cancel* to stop.")
    if stage == "duration":
        return choices("How long should the pass be valid from now?", [
            *(option("gate_duration", _duration(hours), hours) for hours in DURATIONS), cancel,
        ], title="Choose validity", fallback="Reply with: " + ", ".join(map(_duration, DURATIONS)) + ". Or reply *Cancel*.")
    body = (
        f"Confirm a visitor pass for *{draft['visitor_name']}* (CNIC ending in *{draft['cnic_last4']}*).\n"
        f"Arrival: {draft['vehicle_plate'] or 'Walk-in'}\nValidity: {_duration(draft['validity_hours'])}"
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
        draft = {"id": uuid4().hex, "stage": "name"}
        if redis.set(key, json.dumps(draft), ex=900, nx=True):
            return _prompt(resident, draft)
        current = redis.get(key)
        return _prompt(resident, json.loads(current)) if current else {"reply_text": EXPIRED}

    raw = raw or redis.get(key)
    draft = json.loads(raw) if raw else None
    if not draft or draft["id"] != args[0]:
        return {"reply_text": EXPIRED}
    stage = draft["stage"]
    if action == "gate_arrival" and stage == "arrival":
        if args[1] == "walk_in":
            return _advance(redis, resident, raw, draft, stage="duration", vehicle_plate=None)
        if args[1] == "vehicle":
            return _advance(redis, resident, raw, draft, stage="plate")
    if action == "gate_duration" and stage == "duration" and int(args[1]) in DURATIONS:
        return _advance(redis, resident, raw, draft, stage="confirm", validity_hours=int(args[1]))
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
    stage = draft["stage"]
    def select(action, *args):
        return gate_selection(redis, resident, action, [draft["id"], *args], raw=raw)

    if command in {"cancel", "cancel request"}:
        return select("gate_cancel")
    if stage == "name":
        if not 2 <= len(value) <= 100 or not any(char.isalpha() for char in value) or not all(char.isalpha() or char in " .'’-" for char in value):
            return _prompt(resident, draft)
        return _advance(redis, resident, raw, draft, stage="cnic", visitor_name=value)
    if stage == "cnic":
        if not re.fullmatch(r"[0-9]{4}", value):
            return _prompt(resident, draft)
        return _advance(redis, resident, raw, draft, stage="arrival", cnic_last4=value)
    if stage == "arrival" and command in {"walk-in", "by vehicle"}:
        return select("gate_arrival", "walk_in" if command == "walk-in" else "vehicle")
    if stage == "plate":
        try:
            plate = normalize_plate(value)
            if re.fullmatch(r"[0-9]{13}", re.sub(r"[ -]", "", plate)):
                return _prompt(resident, draft)
        except ValueError:
            return _prompt(resident, draft)
        return _advance(redis, resident, raw, draft, stage="duration", vehicle_plate=plate)
    if stage == "duration":
        duration = next((hours for hours in DURATIONS if _duration(hours) == command), None)
        if duration:
            return select("gate_duration", duration)
    if stage == "confirm" and command == "confirm pass":
        return select("gate_confirm")
    return _prompt(resident, draft)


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

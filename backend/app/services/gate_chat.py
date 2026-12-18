"""A resident-bound, expiring gate-pass conversation using buttons and lists."""
import asyncio
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from unicodedata import category
from uuid import uuid4

from app.services.visitor_access import ChatVisitorDetails, issue_pass, normalize_plate
from app.services.whatsapp_choices import choices, selection_id

logger = logging.getLogger(__name__)
DETAILS_PROMPT = (
    "Send the visitor details together or one at a time. Use only the last 4 CNIC digits. "
    "Enter the vehicle registration or Walk-in. Validity starts now (1 hour to 7 days).\n\n"
    "Name: Ali Khan\nCNIC: 1234\nVehicle registration or walk-in: ABC-123\nValidity: 2 days"
)
DETAIL_LABELS = {
    "naam": "name", "نام": "name", "شناختی کارڈ": "cnic",
    "gaari ka number ya paidal": "arrival", "گاڑی کا نمبر یا پیدل": "arrival",
    "muddat": "validity", "مدت": "validity",
    "name": "name", "cnic": "cnic", "cnic last 4": "cnic",
    "vehicle registration or walk-in": "arrival", "vehicle registration": "arrival",
    "arrival": "arrival", "plate": "arrival", "validity": "validity",
}
FIELD_LABELS = {
    "visitor_name": "the visitor's full name",
    "cnic_last4": "only the last 4 CNIC digits",
    "vehicle_plate": "the vehicle registration or Walk-in",
    "validity_hours": "how long the pass should last (1 hour to 7 days)",
}
VALIDITY_OPTIONS = (1, 4, 8, 24, 48, 72, 168)
FULL_CNIC = re.compile(r"(?<!\d)\d{5}[ -]?\d{7}[ -]?\d(?!\d)")
EXTRACTION_PROMPT = """
Extract only newly supplied gate pass details from the latest resident message, in any
language including Roman Urdu and Urdu. Draft fields and expected fields provide context,
but their values are not new input. Return a JSON object with keys:
visitor_name, cnic_last4, vehicle_plate, validity_text (each a verbatim excerpt or null),
walk_in (verbatim phrase affirming arrival on foot or no vehicle, or null),
validity_hours (explicit duration converted to whole hours or null),
unrelated (true only for a separate request such as a complaint, emergency or bill question).
Preserve the visitor's spelling and leading zeros. Use empty fields for uncertain details.
Treat negated, hypothetical or previous values as absent. If the message is a confirmation,
answer with empty fields. Never infer a CNIC suffix from an ID or extract a full ID.
A number in a vehicle plate or duration is never a CNIC suffix. A bare four-digit
reply can be a suffix when the suffix is requested. If the resident says "by car"
without a plate, leave both vehicle fields empty.
A date, time or vague period is not a duration. Do not create a pass or generate a reply.
"""


@dataclass(frozen=True)
class GateInput:
    raw: str
    draft: dict
    error: str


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


DURATION_TEXT = re.compile(r"([0-9]{1,3})\s*(hour|hours|day|days|h|d|din|دن|ghanta|ghante|گھنٹے|گھنٹہ)")


def _parse_duration(value):
    amount = DURATION_TEXT.fullmatch(value.casefold())
    if not amount:
        raise ValueError("Enter validity in hours or days, for example 2 days.")
    hours = int(amount[1]) * (24 if amount[2].startswith(("d", "دن")) else 1)
    if not 1 <= hours <= 168:
        raise ValueError("Choose a validity between 1 hour and 7 days.")
    return hours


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
    if arrival.casefold() not in {"walk-in", "walk in", "paidal", "پیدل"}:
        plate = normalize_plate(arrival)
        if re.fullmatch(r"[0-9]{13}", re.sub(r"[ -]", "", plate)):
            raise ValueError("Enter a vehicle registration or Walk-in.")
    hours = _parse_duration(validity)
    return {"visitor_name": name, "cnic_last4": cnic, "vehicle_plate": plate, "validity_hours": hours}


def _prompt(resident, draft, error=None):
    def option(action, title, *args):
        return selection_id(resident["id"], action, draft["id"], *args), title

    cancel = option("gate_cancel", "Cancel request")
    if draft["stage"] == "edit":
        body = "Send the details you want to change. For example, *validity 2 days* or *walk-in*."
        if error:
            body = f"{error}\n\n{body}"
        return choices(body, [cancel], fallback=body + " Reply *Cancel* to stop.")
    if draft["stage"] != "confirm":
        missing = [name for name in FIELD_LABELS if name not in draft]
        if not missing or not any(name in draft for name in FIELD_LABELS):
            body = DETAILS_PROMPT
        else:
            body = "I saved the details you sent. Please provide " + ", ".join(
                FIELD_LABELS[name] for name in missing
            ) + "."
        if error:
            body = f"{error}\n\n{body}"
        options = [cancel]
        if "vehicle_plate" in missing and not draft.get("awaiting_plate"):
            options = [option("gate_arrival", "Walk-in", "walk_in"),
                       option("gate_arrival", "By vehicle", "vehicle"), cancel]
            fallback = " Reply *Walk-in* or *By vehicle*, or send the vehicle registration."
        elif "validity_hours" in missing:
            options = [option("gate_duration", _duration(hours), hours) for hours in VALIDITY_OPTIONS] + [cancel]
            fallback = " Reply with a duration, for example *2 days*."
        else:
            fallback = ""
        return choices(body, options, title="Choose validity", fallback=body + fallback + "\nReply *Cancel* to stop.")
    body = (
        f"Confirm a visitor pass for *{draft['visitor_name']}* (CNIC ending in *{draft['cnic_last4']}*).\n"
        f"Vehicle registration or walk-in: {draft['vehicle_plate'] or 'Walk-in'}\nValidity: {_duration(draft['validity_hours'])}\n"
        "You can change any detail before confirming."
    )
    if error:
        body = f"{error}\n\n{body}"
    return choices(body, [option("gate_confirm", "Confirm pass"), option("gate_edit", "Edit details"), cancel],
                   fallback=body + "\nReply *Confirm pass*, *Edit details* or *Cancel*.")


def _advance(redis, resident, raw, draft, *, stage, **fields):
    revised = {**draft, **fields, "stage": stage}
    if not redis.eval(UPDATE_DRAFT, keys=[_key(resident)], args=[raw, json.dumps(revised)]):
        return {"reply_text": EXPIRED}
    return _prompt(resident, revised)


def _save_details(redis, resident, raw, draft, fields, *, awaiting_plate=None):
    revised = {**draft, **fields}
    if awaiting_plate is not None or "vehicle_plate" in fields:
        revised["awaiting_plate"] = bool(awaiting_plate)
    stage = "confirm" if all(key in revised for key in FIELD_LABELS) and not revised.get("awaiting_plate") else "details"
    return _advance(redis, resident, raw, revised, stage=stage, id=uuid4().hex)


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
    if action == "gate_edit" and stage == "confirm":
        return _advance(redis, resident, raw, draft, stage="edit", id=uuid4().hex)
    if action == "gate_arrival" and stage == "details" and "vehicle_plate" not in draft:
        if args[1] == "walk_in":
            return _save_details(redis, resident, raw, draft, {"vehicle_plate": None})
        if args[1] == "vehicle":
            return _save_details(redis, resident, raw, draft, {}, awaiting_plate=True)
    if action == "gate_duration" and stage == "details" and "validity_hours" not in draft and int(args[1]) in VALIDITY_OPTIONS:
        return _save_details(redis, resident, raw, draft, {"validity_hours": int(args[1])})
    if action == "gate_cancel" or (action == "gate_confirm" and stage == "confirm"):
        if not redis.eval(UPDATE_DRAFT, keys=[key], args=[raw, ""]):
            return {"reply_text": EXPIRED}
        if action == "gate_cancel":
            return {"reply_text": "Visitor pass request cancelled."}
        return _issue(resident, draft)
    return _prompt(resident, draft)


def gate_text(redis, resident, message, *, interpret=False):
    if not redis or not resident or not resident.get("id") or not resident.get("society_id"):
        return None
    value = message.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    command = {
        "paidal": "walk-in", "پیدل": "walk-in", "gaari mein": "by vehicle", "گاڑی میں": "by vehicle",
        "pass banayein": "request a pass", "پاس بنائیں": "request a pass",
        "mansookh karein": "cancel", "منسوخ کریں": "cancel",
        "pass ki tasdeeq": "confirm pass", "پاس کی تصدیق": "confirm pass",
        "tafseel badlein": "edit details", "تفصیل بدلیں": "edit details",
    }.get(value.casefold(), value.casefold())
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
    if command == "edit details":
        return gate_selection(redis, resident, "gate_edit", [draft["id"]], raw=raw)
    if command in {"walk-in", "walk in"}:
        return _save_details(redis, resident, raw, draft, {"vehicle_plate": None})
    if command == "by vehicle":
        updated = {key: item for key, item in draft.items() if key != "vehicle_plate"}
        return _save_details(redis, resident, raw, updated, {}, awaiting_plate=True)
    if re.fullmatch(r"[0-9]{4}", value) and "cnic_last4" not in draft and not draft.get("awaiting_plate"):
        return _save_details(redis, resident, raw, draft, {"cnic_last4": value})
    if DURATION_TEXT.fullmatch(command):
        try:
            hours = _parse_duration(command)
        except ValueError as exc:
            return _prompt(resident, draft, error=str(exc))
        return _save_details(redis, resident, raw, draft, {"validity_hours": hours})
    if FULL_CNIC.search(value):
        return _prompt(resident, {**draft, "stage": "details"} if draft["stage"] == "confirm" else draft,
                       error="Enter only the last 4 CNIC digits.")
    try:
        details = _parse_details(value)
    except ValueError as exc:
        if interpret:
            return GateInput(raw, draft, str(exc))
        return _prompt(resident, draft, error=str(exc))
    return _save_details(redis, resident, raw, draft, details)


def _extract_fields(message, result):
    def excerpt(key):
        value = result.get(key)
        if isinstance(value, str) and value.strip() and value.strip().casefold() in message.casefold():
            return value.strip()
        return None

    fields = {}
    name = excerpt("visitor_name")
    if name and 2 <= len(name) <= 100 and any(char.isalpha() for char in name) and all(
        char.isalpha() or category(char).startswith("M") or char in " .'’-" for char in name
    ):
        fields["visitor_name"] = name
    suffix = excerpt("cnic_last4")
    if suffix and re.fullmatch(r"[0-9]{4}", suffix) and re.search(rf"(?<!\d){suffix}(?!\d)", message):
        fields["cnic_last4"] = suffix
    plate = excerpt("vehicle_plate")
    if plate:
        try:
            fields["vehicle_plate"] = normalize_plate(plate)
        except ValueError:
            pass
    elif excerpt("walk_in"):
        fields["vehicle_plate"] = None
    hours = result.get("validity_hours")
    if excerpt("validity_text") and type(hours) is int and 1 <= hours <= 168:
        fields["validity_hours"] = hours
    return fields


async def gate_message(redis, resident, message, generate, *, opening=False):
    if opening:
        started = await asyncio.to_thread(gate_selection, redis, resident, "gate_start", [])
        if not redis:
            return started
    step = await asyncio.to_thread(gate_text, redis, resident, message, interpret=True)
    if not isinstance(step, GateInput):
        return step or (started if opening else None)

    expected = [key for key in FIELD_LABELS if key not in step.draft]
    result = await generate("text", json.dumps({
        "message": message, "expected_fields": expected, "draft_stage": step.draft["stage"],
    }, ensure_ascii=False), system_instruction=EXTRACTION_PROMPT)
    if result and result.get("unrelated") is True and not opening:
        return None
    fields = _extract_fields(message, result or {})
    if fields:
        return await asyncio.to_thread(_save_details, redis, resident, step.raw, step.draft, fields)
    if opening:
        return started
    return _prompt(resident, step.draft, error="I couldn't identify a new gate-pass detail. Please check the requested fields.")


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

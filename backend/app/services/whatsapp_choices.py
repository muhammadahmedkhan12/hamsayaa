"""WhatsApp-native replies and expiring, resident-bound selection IDs."""
import hashlib
import hmac
import time

from app.core.config import settings


def selection_id(resident_id: str, action: str, *args: str) -> str:
    payload = ":".join((action, str(int(time.time()) + 1200), *map(str, args)))
    return f"{payload}:{_signature(resident_id, payload)}"


def _signature(resident_id: str, payload: str) -> str:
    key = settings.WHATSAPP_APP_SECRET or settings.JWT_SECRET_KEY
    return hmac.new(key.encode(), f"{resident_id}:{payload}".encode(), hashlib.sha256).hexdigest()[:24]


def read_selection(resident_id: str, value: str):
    payload, _, signature = value.rpartition(":")
    parts = payload.split(":")
    if (
        len(parts) < 2 or not parts[1].isascii() or not parts[1].isdigit()
        or len(parts[1]) > 11 or int(parts[1]) < time.time()
        or not signature.isascii() or not hmac.compare_digest(signature, _signature(resident_id, payload))
    ):
        return None
    return parts[0], parts[2:]


def choices(body, options, *, title="Choose an option", fallback=None, use_list=False):
    """Each option is (signed id, title[, description])."""
    if not options:
        return {"reply_text": body}
    if len(options) > 10 or any(len(option[0]) > 200 for option in options):
        raise ValueError("WhatsApp options exceed the platform limits")
    if len(options) <= 3 and not use_list:
        action = {"buttons": [
            {"type": "reply", "reply": {"id": op[0], "title": op[1][:20]}}
            for op in options
        ]}
        kind = "button"
    else:
        action = {"button": title[:20], "sections": [{"rows": [
            {"id": op[0], "title": op[1][:24], **({"description": op[2][:72]} if len(op) > 2 and op[2] else {})}
            for op in options
        ]}]}
        kind = "list"
    return {
        "reply_text": fallback or body,
        "interactive": {"type": kind, "body": {"text": body[:1024]}, "action": action},
    }

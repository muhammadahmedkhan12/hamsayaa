"""Match complete, read-only service requests. Never infer a write from a keyword."""
import re
import unicodedata

from app.services.amenity_booking import amenities_menu, resident_reservations
from app.services.gate_chat import gate_menu
from app.services.resident_actions import complaint_action, dues_status, poll_action, resident_menu
from app.services.whatsapp_choices import choices, selection_id

# Full matches leave messages with visitor details, faults or emergencies to the
# existing conversation handler. In particular, "mere paas ..." is not a pass.
_PREFIX = (
    r"(?:(?:hello|hi|hey|salam|aoa|assalam o alaikum|السلام علیکم|please|plz|pls|براہ کرم|"
    r"i need|i want|i would like|can i get|can you|show me|show|open|book|create|"
    r"generate|issue|request|a|an|the|my|mujhe|mujhay|mjhe|mjhy|mjy|muje|mujhy|mujay|"
    r"mera|mere|meri|apna|apni|مجھے|میرا|میرے|میری|ایک|ek|aik) )*"
)
_SUFFIX = (
    r"(?: (?:please|plz|pls|chahiye|chahye|chaiye|chahie|chahiay|chahiyay|"
    r"banana|banwana|banani|bana|banado|banao|banayein|bna|bnao|bnado|bnana|"
    r"karna|karni|karwa|karo|kro|kar|kr|dein|den|do|dijiye|dikhao|dikha|"
    r"dikhayein|dekhn[ai]|batao|btao|bhejo|send|book|create|generate|"
    r"issue|hai|ha|hy|hain|hey|he|tha|تھا|kya hai|کا سٹیٹس|چاہیے|چاہیئے|چاہئے|بنانا|بنوانا|بنا|"
    r"بنائیں|بناؤ|دیں|دو|دکھائیں|دکھاؤ|بتائیں|بھیجیں|کرنا|کرنی|کریں|کر|بک|ہے|ہیں))*"
)
_SERVICES = {
    "gate": (r"(?:gate|guest|vis[iy]tor|entry|گیٹ|گیسٹ|وزیٹر|وزٹر|گیٹ کا|"
             r"mehm[ae]+n (?:ka|ke liye)|مہمان (?:کا|کے لیے|کے لئے)) ?(?:gate )?(?:pass|paas|pas|پاس|گیٹ پاس)"),
    "menu": (r"menu|main menu|services|service menu|options|help|مدد|مینو|سہولیات|سروسز|سہولتیں|"
             r"(?:kuch |thora |koi |zaroori )?ka+m|madad|help me|i have a request|"
             r"(?:کچھ |تھوڑا |ضروری )?کام|آپ سے کام|آپ کی مدد|مدد کی ضرورت|"
             r"ap se ka+m|aap se ka+m|aap ki madad|madad ki zaroorat"),
    "complaints": r"complaints|complaint status|complaint updates|shikayatein|shikayat ka status|شکایات|شکایت کی صورتحال|شکایت کا اسٹیٹس",
    "polls": r"polls?|community polls|voting|پول|ووٹنگ|پولز",
    "bookings": r"reservations|bookings|book ki hui sahulatein|بکنگ کی تفصیل|ریزرویشنز",
    "amenities": r"amenity|amenities|facility|facilities|sahulat|سہولت|سہولت کی بکنگ|بکنگ",
    "dues": r"dues|dues status|maintenance dues|bill status|payment status|voucher|baqaya|بقایا|واجبات|بل کی تفصیل|بل کا اسٹیٹس",
}
_REQUESTS = {key: re.compile(_PREFIX + "(?:" + value + ")" + _SUFFIX)
             for key, value in _SERVICES.items()}


def service_request(message):
    text = unicodedata.normalize("NFKC", message).casefold()
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"[\u064b-\u065f\u200c-\u200f]", "", text)
    text = " ".join(re.sub(r"[،,؟?!۔.\-]", " ", text).split())
    if not text or len(text) > 110 or len(text.split()) > 18:
        return None
    return next((key for key, pattern in _REQUESTS.items() if pattern.fullmatch(text)), None)


def open_service(resident, service):
    if service == "gate":
        return gate_menu(resident)
    if service == "menu":
        return resident_menu(resident)
    if service == "amenities":
        result = amenities_menu(resident)
    elif service == "bookings":
        result = resident_reservations(resident, "amenity_bookings", [])
    elif service == "dues":
        result = dues_status(resident)
    elif service == "complaints":
        result = complaint_action(resident, "complaint_status", [])
    elif service == "polls":
        result = poll_action(resident, "polls", [])
    else:
        raise ValueError("Unknown service")
    if result.get("interactive"):
        return result
    return choices(result["reply_text"], [
        (selection_id(resident["id"], "resident_menu"), "View services")
    ])

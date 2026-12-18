"""Language choices for the WhatsApp channel. The Redis value contains only a locale."""
import asyncio
import hashlib
import logging
import re
from functools import lru_cache

from app.services.resident_copy import COPY, PATTERNS, PREFIXES

logger = logging.getLogger(__name__)
LANGUAGES = {"en": "English", "ur": "Urdu in Urdu script", "roman": "Roman Urdu in Latin script"}
SWITCH = {
    "english": "en", "english please": "en", "انگریزی": "en",
    "urdu": "ur", "اردو": "ur", "urdu mein": "ur", "اردو میں": "ur",
    "roman urdu": "roman", "roman urdu mein": "roman", "رومن اردو": "roman",
}
ROMAN = set("apna apne apni salam assalam aoa hanji kardo krdo banado bta dein chahie karwana karwani dikhayen chahye chahiyye bhai kidhar chahta chahti kahan hogi hogaya hua kab ayega kab tak kab hai kitne bata dein masla darkhwast mansookh tasdeeq tafseel badlein paidal mujhe mujhay mjhe mjhy mera meri mere hamara hamari hamain humein humara humari muje hai hain hy ha hein tha thi hoon hun han ji nahi nahin nhi nai kya kia ka ki ke ko kaise kese kaisay mein mai main kab kahan kis kyun kyu krna karna karni krni karo kro kar karen karein karain karwa dein den batao batain batayein btao chahiye chahye chaiye chaheye banayein bana banao banwana bhej bhejo dikhao dikhayein wala wali walay hua hui gaya gya gayi raha rahi rahe abhi tak ho se aur par pani paani bijli kharab band shikayat mehman mehmaan gaari gari kitna kitni salam assalamualaikum shukriya kal aaj subah shaam".split())
ENGLISH = set("i me my need want where when how can could would the please show send check an is are not isn't working what what's why book report request need create help dues balance hello thanks thank change open have haven't hasn't still paid received see give tell get issue for fix there was".split())


def detect(text, previous="en", *, voice=False):
    clean = " ".join((text or "").casefold().strip(" .!?؟").split())
    if clean in SWITCH:
        return SWITCH[clean]
    words = re.findall(r"[a-z']+", clean)
    roman = sum(word in ROMAN for word in words)
    english = sum(word in ENGLISH for word in words)
    # A name, registration, amount or an English menu label is not a language switch.
    script = bool(re.search(r"[ؠ-يٮ-ۓ]", clean))
    if script or (roman and roman >= english):
        if voice:
            return "ur" if previous == "ur" else "roman"
        return "ur" if script else "roman"
    if (english and not (roman and english == roman + 1 and "please" in words)) or clean in {"hi", "good morning", "good evening"}:
        return "en"
    return previous


@lru_cache(maxsize=4096)
def _cache(key):
    return {}


def _preference(redis, phone, text, voice):
    number = re.sub(r"\D", "", phone or "")
    if not number:
        return detect(text, voice=voice)
    key = "wa:language:" + hashlib.sha256(number.encode()).hexdigest()
    cached = _cache(key)
    old = cached.get("language", "en")
    if redis is not None:
        try:
            stored = redis.get(key)
            if isinstance(stored, bytes):
                stored = stored.decode()
            if stored in LANGUAGES:
                old = stored
        except Exception:
            logger.warning("Language store unavailable, using local preference")
    new = detect(text, old, voice=voice)
    cached["language"] = new
    if redis is not None and text and (new != old or text.strip().casefold() in SWITCH):
        try:
            redis.set(key, new)
        except Exception:
            logger.warning("Language preference cached locally only")
    return new


async def preference(redis, phone, text="", *, voice=False):
    return await asyncio.to_thread(_preference, redis, phone, text, voice)


def _pick(pair, lang):
    return pair[0 if lang == "roman" else 1]


def translate(line, lang):
    if lang == "en" or not line:
        return line
    if line in COPY:
        return _pick(COPY[line], lang)
    for prefix, pair in PREFIXES.items():
        if line.startswith(prefix):
            return _pick(pair, lang) + line[len(prefix):]
    if line.startswith("Status: "):
        return ("Haalat: " if lang == "roman" else "حالت: ") + translate(line[8:], lang)
    if line.startswith("I saved the details you sent. Please provide "):
        fields = line.split("Please provide ", 1)[1].rstrip(".").split(", ")
        return ("Ab yeh bhejein: " if lang == "roman" else "اب یہ بھیجیں: ") + ", ".join(translate(f, lang) for f in fields)
    if " · " in line:
        fields = line.split(" · ")
        if fields[-1] in COPY:
            return " · ".join(_pick(COPY[f], lang) if f in COPY else f for f in fields)
    for pattern, pair in PATTERNS:
        match = pattern.fullmatch(line)
        if match:
            values = list(match.groups())
            if values and (line.startswith("Choose a ") or line.startswith("There is no ")) and values[0] in COPY:
                values[0] = _pick(COPY[values[0]], lang)
            return _pick(pair, lang).format(*values)
    return line


def render(text, lang):
    if not text or lang == "en":
        return text
    if text.startswith("⚠️ *AI CONCIERGE TEMPORARILY BUSY*"):
        return _pick(("Filhal jawab dena mumkin nahi. Thori dair baad koshish karein. Zaroori kaam ke liye society office se rabta karein.",
                      "فی الحال جواب دینا ممکن نہیں۔ تھوڑی دیر بعد کوشش کریں۔ ضروری کام کے لیے سوسائٹی دفتر سے رابطہ کریں۔"), lang)
    if text.startswith(("Yeh poll *", "Aapka vote *", "Aap pehle hi *", "Shukriya! Aapka vote *")):
        text = text.split("\n\n_(", 1)[0]
    for before, pair in FALLBACKS:
        text = text.replace(before, "\n" + _pick(pair, lang))
    lines = text.split("\n")
    # Preserve administrator-written poll questions and options as supplied.
    if text.startswith("🗳️ *COMMUNITY POLL:") and "❓ *Question:*" in lines and "⏳ *Voting Deadline:*" in text:
        start = lines.index("❓ *Question:*") + 1
        end = next(i for i, line in enumerate(lines) if line.startswith("⏳ *Voting Deadline:*"))
        return "\n".join(line if start <= i < end and line != "📋 *Options:*" else translate(line, lang)
                         for i, line in enumerate(lines))
    return "\n".join(translate(line, lang) for line in lines)


def localize(payload, lang):
    if lang == "en":
        return payload
    from copy import deepcopy
    result = deepcopy(payload)
    result["reply_text"] = render(result.get("reply_text", ""), lang)
    menu = result.get("interactive")
    if not menu:
        return result
    action = menu["action"]
    rows = [item["reply"] for item in action.get("buttons", [])]
    for section in action.get("sections", []):
        rows.extend(section.get("rows", []))
    if "button" in action:
        action["button"] = translate(action["button"], lang)[:20]
    # Poll text, votes, staff and facility names are data, not interface labels.
    poll = any(row["id"].startswith("poll_vote:") for row in rows)
    if not poll:
        menu["body"]["text"] = render(menu["body"]["text"], lang)[:1024]
    for row in rows:
        kind = row["id"].split(":", 1)[0]
        if kind == "poll_options" and poll:
            row["title"] = translate(row["title"], lang)[:24]
        elif kind not in {"poll_vote", "poll_options", "technician", "complaint_detail", "amenity_details"} and not (
            kind == "amenity_days" and "description" in row
        ):
            row["title"] = translate(row["title"], lang)[:20 if "buttons" in action else 24]
        if row.get("description") and kind in {"availability", "complaint_detail", "technician"}:
            row["description"] = render(row["description"], lang)[:72]
    return result



FALLBACKS = [
    ("Thanks for reporting the issue. ", ("Shukriya!", "شکریہ!")),
    (" Reply *Cancel* to stop.", ("Rokne ke liye *Mansookh karein* likhein.", "روکنے کے لیے *منسوخ کریں* لکھیں۔")),
    (" Reply *Walk-in* or *By vehicle*, or send the vehicle registration.", ("Paidal ya Gaari mein likhein, ya gaari ka number bhejein.", "پیدل یا گاڑی میں لکھیں، یا گاڑی کا نمبر بھیجیں۔")),
    (" Reply with a duration, for example *2 days*.", ("Muddat likhein, jaise *2 din*.", "مدت لکھیں، جیسے *2 دن*۔")),
]


async def notification(phone, text):
    from app.db.supabase import _redis_client
    return render(text, await preference(_redis_client, phone))

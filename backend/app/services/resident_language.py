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
ROMAN = frozenset("""
    mjy mujhy mujay kaam madad bna bnao bnado bnana chahiay chahiyay dikha dekhna dekhni baqaya sahulat shikayatein
    aaj abhi aoa apna apne apni assalam assalamualaikum aur ayega badlein bana banado
    banao banayein band banwana bata batain batao batayein bhai bhej bhejo bijli bta btao
    chaheye chahie chahiye chahiyye chahta chahti chahye chaiye darkhwast dein den dikhao
    dikhayein dikhayen gaari gari gaya gayi gya ha hai hain hamain hamara hamari han
    hanji hein ho hogaya hogi hoon hua hui humara humari humein hun hy ji ka kab kahan
    kaisay kaise kal kar karain kardo karein karen karna karni karo karwa karwana karwani
    ke kese kharab ki kia kidhar kis kitna kitne kitni ko krdo krna krni kro kya kyu kyun
    mai main mansookh masla mehmaan mehman mein mera mere meri mjhe mjhy muje mujhay
    mujhe nahi nahin nai nhi paani paidal pani par raha rahe rahi salam se shaam shikayat
    shukriya subah tafseel tak tasdeeq tha thi wala walay wali
""".split())
ENGLISH = frozenset("""
    an are balance book can change check could create dues fix for get give hasn't have
    haven't hello help how i is isn't issue me my need not open paid please received
    report request see send show still tell thank thanks the there want was what what's
    when where why working would
""".split())


def detect(text, previous="en", *, voice=False, spoken_language=None):
    clean = " ".join((text or "").casefold().strip(" .!?؟").split())
    if clean in SWITCH:
        return SWITCH[clean]
    # A transcription can use English wording even when the speaker used Urdu.
    if voice and spoken_language == "ur":
        return "ur" if previous == "ur" else "roman"
    if voice and spoken_language == "en":
        return "en"
    words = re.findall(r"[a-z']+", clean)
    roman = sum(word in ROMAN for word in words)
    english = sum(word in ENGLISH for word in words)
    # A name, registration, amount or an English menu label is not a language switch.
    if clean in {"main menu", "show menu", "english menu"}:
        return "en"
    script = bool(re.search(r"[ؠ-يٮ-ۓ]", clean))
    if script or (roman and roman >= english - int("please" in words)):
        if voice:
            return "ur" if previous == "ur" else "roman"
        return "ur" if script else "roman"
    if english or clean in {"hi", "good morning", "good evening"}:
        return "en"
    return previous


@lru_cache(maxsize=4096)
def _cache(key):
    return {}


def _preference(redis, phone, text, voice, spoken_language=None):
    number = re.sub(r"\D", "", phone or "")
    if not number:
        return detect(text, voice=voice, spoken_language=spoken_language)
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
    new = detect(text, old, voice=voice, spoken_language=spoken_language)
    cached["language"] = new
    if redis is not None and text and (new != old or text.strip().casefold() in SWITCH):
        try:
            redis.set(key, new)
        except Exception:
            logger.warning("Language preference cached locally only")
    return new


async def preference(redis, phone, text="", *, voice=False, spoken_language=None):
    return await asyncio.to_thread(_preference, redis, phone, text, voice, spoken_language)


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
    # Account instructions are maintained by the society and must stay verbatim.
    if "*Society Bank Account:*" in lines:
        idx = lines.index("*Society Bank Account:*")
        return "\n".join(translate(line, lang) if i <= idx or i == len(lines) - 1 else line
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

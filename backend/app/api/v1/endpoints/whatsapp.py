from fastapi import APIRouter, Request, HTTPException, Query, Response, status, BackgroundTasks
from app.core.config import settings
from app.services.resident_language import SWITCH, localize, preference
from app.core.security import verify_whatsapp_signature
from app.db.supabase import db_service
from app.services.gemini import gemini_engine
from app.services.whatsapp import whatsapp_service
from app.services.amenity_booking import amenities_menu, amenity_selection, resident_reservations
from app.services.complaint_booking import complaint_booking
from app.services.gate_chat import gate_menu, gate_selection
from app.services.resident_actions import complaint_action, dues_status, poll_action, resident_menu
from app.services.whatsapp_choices import read_selection
import asyncio
import logging
from time import monotonic

router = APIRouter()
logger = logging.getLogger(__name__)

# Persistent Redis Deduplication Client
try:
    from upstash_redis import Redis
    redis_client = Redis(url=settings.UPSTASH_REDIS_REST_URL, token=settings.UPSTASH_REDIS_REST_TOKEN) if (settings.UPSTASH_REDIS_REST_URL and settings.UPSTASH_REDIS_REST_TOKEN) else None
except Exception:
    redis_client = None

DEFAULT_SOCIETY_ID = "a1b2c3d4-e5f6-7890-abcd-111111111111"

# In-memory fallback cache for Meta webhooks
PROCESSED_MESSAGE_IDS = set()
MAX_PROCESSED_CACHE = 1000

@router.get("/webhook")
async def verify_webhook(
    mode: str = Query(None, alias="hub.mode"),
    token: str = Query(None, alias="hub.verify_token"),
    challenge: str = Query(None, alias="hub.challenge"),
):
    """
    Meta Cloud API Webhook Handshake Verification.
    Validates hub.verify_token against WHATSAPP_VERIFY_TOKEN.
    """
    if mode and token:
        if mode == "subscribe" and token == settings.WHATSAPP_VERIFY_TOKEN:
            logger.info("Meta WhatsApp Webhook successfully verified.")
            return Response(content=challenge, media_type="text/plain")
        else:
            raise HTTPException(status_code=403, detail="Verification token mismatch")
    raise HTTPException(status_code=400, detail="Missing verification parameters")


def handle_resident_interaction(resident, value):
    selection = read_selection(resident["id"], value) if isinstance(value, str) else None
    if not selection:
        return {**resident_menu(resident), "reply_text": "This selection expired. Reply with your request to continue."}
    action, args = selection
    if action == "gate_menu":
        return gate_menu(resident)
    if action in {"gate_start", "gate_arrival", "gate_duration", "gate_confirm", "gate_cancel", "gate_edit"}:
        return gate_selection(gemini_engine.redis, resident, action, args)
    if not db_service.client:
        return {"reply_text": "This service is temporarily unavailable. Please try again."}
    if action in {"availability", "other_time", "technician", "technicians"}:
        return complaint_booking.handle_tap(resident, action, args)
    if action == "amenities":
        return amenities_menu(resident, int(args[0]) if args else 0)
    if action in {"amenity_days", "amenity_slots", "amenity_party", "amenity_confirm", "amenity_reserve"}:
        return amenity_selection(resident, action, args)
    if action in {"amenity_bookings", "amenity_details", "amenity_cancel"}:
        return resident_reservations(resident, action, args)
    if action in {"complaint_status", "complaint_detail", "complaint_close"}:
        return complaint_action(resident, action, args)
    if action in {"polls", "poll_options", "poll_vote"}:
        return poll_action(resident, action, args)
    if action == "dues":
        return dues_status(resident)
    return resident_menu(resident)


async def process_inbound_message(
    msg_id: str,
    sender_phone: str,
    msg_type: str,
    message_text: str,
    media_id: str | None,
    mime_type: str | None = None
):
    """
    Background worker that executes database lookups, Gemini AI inference,
    and outbound WhatsApp dispatch asynchronously without holding up Meta's webhook ACK.
    """
    started = monotonic()
    try:
        clean_phone = sender_phone.replace("+", "").replace(" ", "").replace("-", "")
        formatted_phone = "+" + clean_phone

        # 1. Fast Indexed Resident Lookup in Supabase DB
        resident = db_service.get_resident_by_phone(sender_phone)
        if not resident and db_service.client:
            # Fallback scan for unformatted legacy entries
            res = db_service.client.table("residents").select("*").execute()
            for r in (res.data or []):
                r_phone = r.get("phone_number", "").replace("+", "").replace(" ", "").replace("-", "")
                if r_phone == clean_phone:
                    resident = r
                    break

        # If sender is not a registered resident, do not reply and ignore message completely
        if not resident:
            logger.info(f"--> [Non-Resident Ignored] No registered resident found for {formatted_phone}. Dropping message without reply.")
            return

        logger.info(f"--> RESIDENT MATCHED: {resident.get('name')} (Unit {resident.get('unit_number')})")

        # 3. Media or text message processing
        media_bytes = None
        if media_id:
            print(f"--> DOWNLOADING {msg_type.upper()} MEDIA {media_id}...")
            media_bytes = await whatsapp_service.download_media(media_id)

        # Never infer a language from signed IDs or bare media.
        language = await preference(
            gemini_engine.redis, formatted_phone,
            message_text if msg_type in {"text", "image"} else "",
        )
        if language != "en" or msg_type in {"audio", "voice"}:
            resident = {**resident, "_language": language}
        if msg_type == "text" and message_text.strip().casefold() in SWITCH:
            ai_response = resident_menu(resident)
        elif msg_type == "interactive":
            try:
                ai_response = await asyncio.to_thread(
                    handle_resident_interaction, resident, message_text
                )
            except Exception:
                logger.exception("Could not complete WhatsApp selection")
                ai_response = {"reply_text": "I couldn't complete that selection. Please try again."}
        elif msg_type in ["audio", "voice"] and media_bytes:
            ai_response = await gemini_engine.transcribe_and_process_audio(
                resident=resident,
                audio_bytes=media_bytes,
                mime_type=mime_type or "audio/ogg"
            )
        elif msg_type == "image" and media_bytes:
            ai_response = await gemini_engine.process_image_message(
                resident=resident,
                image_bytes=media_bytes,
                caption=message_text,
                mime_type=mime_type or "image/jpeg"
            )
        else:
            ai_response = await gemini_engine.process_resident_message(
                resident=resident,
                message_text=message_text,
                failed_attempts=0
            )

        ai_response = localize(ai_response, resident.get("_language", language))
        reply_text = ai_response.get("reply_text", "Thank you for contacting Hamsayaa Society Concierge.")

        interactive = ai_response.get("interactive")
        if interactive:
            result = await whatsapp_service.send_interactive_message(formatted_phone, interactive)
            if result.get("status") != "error":
                logger.info("WhatsApp interactive response type=%s latency_ms=%d", msg_type, (monotonic() - started) * 1000)
                return

        # 4. Dispatch Outbound WhatsApp Response
        # Large staff directories can exceed the WhatsApp text-message limit.
        while len(reply_text) > 3500:
            split_at = reply_text.rfind("\n", 0, 3500)
            split_at = split_at if split_at > 0 else 3500
            outbound_res = await whatsapp_service.send_text_message(formatted_phone, reply_text[:split_at])
            if outbound_res.get("status") == "error":
                logger.warning("Failed to deliver part of the WhatsApp response")
                return
            reply_text = reply_text[split_at:].lstrip("\n")
        outbound_res = await whatsapp_service.send_text_message(formatted_phone, reply_text)
        logger.info("WhatsApp text response type=%s status=%s latency_ms=%d",
                    msg_type, outbound_res.get("status", "accepted"), (monotonic() - started) * 1000)

    except Exception as e:
        print(f"--> EXCEPTION IN ASYNC MESSAGE PROCESSOR: {e}")
        logger.error(f"Error processing background message: {e}")


@router.post("/webhook")
async def handle_whatsapp_event(request: Request, background_tasks: BackgroundTasks):
    """
    Meta Cloud API Inbound Event Webhook.
    Instantly returns 200 OK to Meta within milliseconds to eliminate retry storms,
    and delegates AI inference & dispatch to a background worker.
    """
    body_bytes = await request.body()
    signature_header = request.headers.get("X-Hub-Signature-256", "")

    # Guard: Return immediately on empty body (e.g. Meta ping/health check)
    if not body_bytes or not body_bytes.strip():
        return {"status": "ignored", "reason": "Empty request body"}

    # 1. HMAC SHA-256 Signature Verification
    if not verify_whatsapp_signature(body_bytes, signature_header):
        raise HTTPException(status_code=403, detail="Invalid WhatsApp signature")

    try:
        payload = await request.json()
    except Exception as e:
        print(f"--> ERROR PARSING JSON: {e}")
        return {"status": "ignored", "reason": "Invalid JSON body"}
    
    # Parse Meta webhook payload
    try:
        entry = payload.get("entry", [])[0]
        changes = entry.get("changes", [])[0]
        value = changes.get("value", {})
        messages = value.get("messages", [])
        
        if not messages:
            statuses = value.get("statuses", [])
            if statuses:
                for s in statuses:
                    s_status = s.get("status")
                    s_recipient = s.get("recipient_id", "")
                    s_errors = s.get("errors", [])
                    print(f"--> WEBHOOK MESSAGE STATUS UPDATE: {s_status} for recipient {s_recipient}")
                    if s_errors:
                        for err in s_errors:
                            print(f"    ❌ META DELIVERY ERROR: Code {err.get('code')} - {err.get('title')}: {err.get('message')}")
                            if err.get("error_data"):
                                print(f"       Details: {err.get('error_data')}")
            return {"status": "ignored", "reason": "No messages array in payload"}

        msg = messages[0]
        msg_id = msg.get("id", "")
        sender_phone = msg.get("from", "")
        msg_type = msg.get("type", "text")

        # 2. Deduplication Check: Prevent processing identical retries from Meta
        if msg_id:
            if redis_client:
                try:
                    # SET with nx=True sets only if key doesn't exist, with 24-hour expiration
                    is_new = redis_client.set(f"processed_wamid:{msg_id}", "1", ex=86400, nx=True)
                    if not is_new:
                        print(f"--> DUPLICATE WEBHOOK RETRY DROPPED VIA REDIS (ID: {msg_id})")
                        return {"status": "ignored", "reason": "Duplicate message ID"}
                except Exception as e:
                    logger.warning(f"Redis deduplication check failed: {e}")

            if msg_id in PROCESSED_MESSAGE_IDS:
                print(f"--> DUPLICATE WEBHOOK DETECTED IN RAM (ID: {msg_id}). IGNORED TO PREVENT RACE CONDITIONS.")
                return {"status": "ignored", "reason": "Duplicate message ID"}

            PROCESSED_MESSAGE_IDS.add(msg_id)
            if len(PROCESSED_MESSAGE_IDS) > MAX_PROCESSED_CACHE:
                PROCESSED_MESSAGE_IDS.pop()

        media_id = None
        message_text = ""
        mime_type = None

        if msg_type in ["audio", "voice"]:
            media_id = msg.get(msg_type, {}).get("id")
            mime_type = msg.get(msg_type, {}).get("mime_type", "audio/ogg")
            print(f"--> INCOMING VOICE NOTE FROM {sender_phone} (Msg ID: {msg_id}, Media ID: {media_id})")
        elif msg_type == "interactive":
            interactive = msg.get("interactive", {})
            kind = interactive.get("type")
            if kind in {"list_reply", "button_reply"}:
                message_text = interactive.get(kind, {}).get("id", "")
        elif msg_type == "image":
            image_obj = msg.get("image", {})
            media_id = image_obj.get("id")
            message_text = image_obj.get("caption", "")
            mime_type = image_obj.get("mime_type", "image/jpeg")
            logger.info("Received WhatsApp image message %s", msg_id)
        else:
            message_text = msg.get("text", {}).get("body", "")
            logger.info("Received WhatsApp text message %s", msg_id)

        if not sender_phone or (not message_text and not media_id):
            return {"status": "ignored", "reason": "Empty sender phone, text, and media payload"}

        # 3. Hand off execution immediately to BackgroundTasks
        background_tasks.add_task(
            process_inbound_message,
            msg_id=msg_id,
            sender_phone=sender_phone,
            msg_type=msg_type,
            message_text=message_text,
            media_id=media_id,
            mime_type=mime_type
        )

        # 4. Instantly acknowledge Meta within milliseconds (prevents timeout & 5x retries)
        return {"status": "accepted", "id": msg_id}

    except Exception as e:
        print(f"--> EXCEPTION IN WEBHOOK HANDLER: {e}")
        logger.error(f"Error handling WhatsApp webhook event: {e}")
        return {"status": "error", "message": str(e)}

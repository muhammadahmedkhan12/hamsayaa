"""Resident quick actions after WhatsApp has authenticated the sender."""
import hashlib
from datetime import datetime, timezone

from app.core.config import settings
from app.db.supabase import db_service
from app.services.whatsapp_choices import choices, selection_id

GATE_TEXT = "Send your visitor's full name, 13-digit CNIC, vehicle registration (or walk-in), and validity from 1 hour to 7 days."


def gate_menu(resident):
    if not settings.WHATSAPP_GATE_PASS_FLOW_ID:
        return {"reply_text": GATE_TEXT}
    return {
        "reply_text": GATE_TEXT,
        "interactive": {
            "type": "flow", "body": {"text": "Enter your visitor's details to request a gate pass."},
            "action": {"name": "flow", "parameters": {
                "flow_message_version": "3", "flow_id": settings.WHATSAPP_GATE_PASS_FLOW_ID,
                "flow_token": selection_id(resident["id"], "gate_form"),
                "flow_cta": "Visitor details", "flow_action": "navigate",
                "flow_action_payload": {"screen": "VISITOR_DETAILS"},
            }},
        },
    }


def resident_menu(resident):
    return choices("What would you like to do?", [
        (selection_id(resident["id"], action), title)
        for action, title in (
            ("gate_menu", "Visitor pass"), ("amenities", "Book an amenity"),
            ("complaint_status", "My complaints"), ("polls", "Community polls"),
            ("dues", "My dues and receipts"), ("amenity_bookings", "My reservations"),
        )
    ], title="View services", fallback="You can ask for a visitor pass, amenity booking, complaints, polls or dues by typing your request.")


def complaint_action(resident, action, args):
    def tickets():
        return db_service.client.table("complaints").select("id,ticket_number,category,status").eq(
            "society_id", resident["society_id"]
        ).eq("resident_id", resident["id"])

    if action == "complaint_close":
        result = db_service.client.table("complaints").update({"status": "resolved"}).eq(
            "society_id", resident["society_id"]
        ).eq("resident_id", resident["id"]).eq("id", args[0]).in_(
            "status", ["open", "in_progress", "needs_human_review"]
        ).execute().data
        return {"reply_text": "Complaint marked resolved." if result else "This complaint is already closed or unavailable."}
    if action == "complaint_detail":
        rows = tickets().eq("id", args[0]).limit(1).execute().data or []
        if not rows:
            return {"reply_text": "This complaint is no longer available."}
        row = rows[0]
        body = f"*{row['ticket_number']}* · {row['category']} · {row['status'].replace('_', ' ')}"
        options = []
        if row["status"] in {"open", "in_progress", "needs_human_review"}:
            options.append((selection_id(resident["id"], "complaint_close", row["id"]), "Mark resolved"))
        return choices(body, options)
    rows = tickets().order("created_at", desc=True).limit(10).execute().data or []
    if not rows:
        return {"reply_text": "There are no complaints recorded for your account."}
    return choices("Select one of your recent complaints to view its status.", [
        (selection_id(resident["id"], "complaint_detail", row["id"]), row["ticket_number"],
         f"{row['category']} · {row['status'].replace('_', ' ')}")
        for row in rows
    ], title="View complaints", use_list=True,
        fallback="\n".join(f"{row['ticket_number']} · {row['status'].replace('_', ' ')}" for row in rows))


def poll_action(resident, action, args):
    now = datetime.now(timezone.utc).isoformat()
    query = db_service.client.table("polls").select("id,title,options").eq(
        "society_id", resident["society_id"]
    ).eq("is_closed", False).gt("expiry_timestamp", now)
    if action == "polls":
        rows = query.order("expiry_timestamp").limit(10).execute().data or []
        if not rows:
            return {"reply_text": "There are no open community polls."}
        return choices("Choose a poll to view voting options.", [
            (selection_id(resident["id"], "poll_options", row["id"]), row["title"], row["title"])
            for row in rows
        ], title="View polls", use_list=True, fallback="\n".join(row["title"] for row in rows))
    rows = query.eq("id", args[0]).limit(1).execute().data or []
    if not rows:
        return {"reply_text": "This poll is no longer open."}
    poll = rows[0]
    options = poll["options"]
    if not isinstance(options, list) or not all(isinstance(option, str) for option in options):
        return {"reply_text": "This poll's choices are unavailable."}
    if action == "poll_vote":
        index = int(args[1])
        if not 0 <= index < len(options) or _option_version(options[index]) != args[2]:
            return {"reply_text": "The poll options changed. Open the poll again to vote."}
        vote = db_service.cast_vote(poll["id"], resident["id"], options[index]) or {}
        if vote.get("status") in {"success", "updated"}:
            return {"reply_text": f"Your vote for *{options[index]}* was recorded."}
        if vote.get("status") == "already_voted":
            return {"reply_text": "Your household already has a vote recorded for this poll."}
        return {"reply_text": "Your vote could not be recorded. The poll may have closed."}
    page = int(args[1]) if len(args) > 1 else 0
    start = page * 8
    selections = [
        (selection_id(resident["id"], "poll_vote", poll["id"], index, _option_version(option)), option, option)
        for index, option in enumerate(options[start:start + 8], start=start)
    ]
    if page:
        selections.append((selection_id(resident["id"], "poll_options", poll["id"], page - 1), "Previous page"))
    if start + 8 < len(options):
        selections.append((selection_id(resident["id"], "poll_options", poll["id"], page + 1), "Next page"))
    return choices(poll["title"], selections, title="Choose your vote", use_list=True,
                   fallback="Open the poll again or reply with the poll title and your choice.")


def _option_version(option):
    return hashlib.sha256(option.encode()).hexdigest()[:12]


def dues_status(resident):
    rows = db_service.client.table("invoices").select("*").eq("society_id", resident["society_id"]).eq("resident_id", resident["id"]).order(
        "due_date", desc=True
    ).limit(1).execute().data or []
    if not rows:
        return {"reply_text": "There is no voucher on file for your unit."}
    row = rows[0]
    text = f"Latest voucher · due {row['due_date']}\nStatus: {row['status'].replace('_', ' ')}"
    if row.get("receipt_image_url") or row.get("receipt_url"):
        text += "\nReceipt received."
    elif row["status"] not in {"paid", "verified"}:
        text += "\nYou can reply with a photo of your transfer receipt."
    return {"reply_text": text}

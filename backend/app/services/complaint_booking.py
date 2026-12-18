from datetime import datetime, timedelta, timezone
import logging
import re

from app.db.supabase import db_service
from app.services.whatsapp_choices import choices, selection_id

logger = logging.getLogger(__name__)

ROLE_BY_CATEGORY = {
    "Water & Plumbing": "plumbing",
    "Electrical & Power": "electrical",
    "Elevators & Lifts": "elevator",
    "Sanitation & Waste": "sanitation",
    "Security & Parking": "security",
    "General Maintenance & Repair": "general_maintenance",
}

ROLE_LABELS = {
    "plumbing": "plumber",
    "electrical": "electrician",
    "elevator": "lift technician",
    "power_backup": "generator or HVAC technician",
    "sanitation": "sanitation worker",
    "security": "security staff member",
    "grounds": "gardener",
    "general_maintenance": "maintenance technician",
}

AVAILABILITY_PROMPT = (
    "When will you be available for a visit? Please reply with a day and time "
    "or time window, for example: Tomorrow from 4 to 6 pm."
)


def _reply(text: str, status: str = "success", **fields) -> dict:
    return {"status": status, "intent": "complaint_booking", "reply_text": text, **fields}


def unavailable() -> dict:
    return _reply("I couldn't save your complaint details right now. Please try again shortly.", status="error")


class ComplaintBooking:
    def _drafts(self, resident: dict):
        return (
            db_service.client.table("complaint_drafts").select("*")
            .eq("resident_id", resident["id"]).eq("society_id", resident["society_id"])
        )

    def load(self, resident: dict) -> dict | None:
        if not db_service.client or not resident or not resident.get("id") or not resident.get("society_id"):
            return None
        rows = self._drafts(resident).limit(1).execute().data
        return rows[0] if rows else None

    def start(
        self, resident: dict, category: str, description: str,
        photo_url: str | None = None, requested_role: str | None = None,
    ) -> dict:
        if not db_service.client or not resident or not resident.get("id") or not resident.get("society_id"):
            return unavailable()
        category = category if category in ROLE_BY_CATEGORY else "General Maintenance & Repair"
        role = ROLE_BY_CATEGORY[category]
        if (category, requested_role) in {
            ("Electrical & Power", "power_backup"),
            ("General Maintenance & Repair", "power_backup"),
            ("General Maintenance & Repair", "grounds"),
        }:
            role = requested_role
        try:
            result = db_service.client.table("complaint_drafts").upsert({
                "resident_id": resident["id"],
                "society_id": resident["society_id"],
                "category": category,
                "description": description,
                "photo_url": photo_url,
                "service_role": role,
            }, on_conflict="resident_id", ignore_duplicates=True).execute()
            if not result.data:
                draft = self.load(resident)
                if draft:
                    return self.prompt(draft, "You already have a complaint in progress. Reply *cancel* to start over.")
                return unavailable()
            return _reply(f"Thanks for reporting the issue. {AVAILABILITY_PROMPT}")
        except Exception:
            logger.exception("Could not start a complaint booking")
            return unavailable()

    def _technicians(self, draft: dict) -> list[dict]:
        options = []
        page_size = 500
        while True:
            rows = (
                db_service.client.table("employees").select("id,name,role,shift")
                .eq("society_id", draft["society_id"]).eq("service_role", draft["service_role"])
                .order("name").order("id").range(len(options), len(options) + page_size - 1)
                .execute().data or []
            )
            options.extend(rows)
            if len(rows) < page_size:
                return options

    def set_availability(self, draft: dict, availability: str) -> dict:
        options = self._technicians(draft)
        rows = (
            db_service.client.table("complaint_drafts")
            .update({"resident_availability": availability, "technician_options": options})
            .eq("id", draft["id"]).is_("resident_availability", "null").execute().data
        )
        if not rows:
            return _reply("Your complaint details changed. Please reply again to continue.")
        return self.prompt(rows[0])

    def prompt(self, draft: dict, prefix: str = "", page: int = 0) -> dict:
        resident_id = draft.get("resident_id")
        if not draft["resident_availability"]:
            text = "\n\n".join(filter(None, [prefix, AVAILABILITY_PROMPT]))
            if not resident_id:
                return _reply(text)
            tomorrow = datetime.now(timezone(timedelta(hours=5))).date() + timedelta(days=1)
            options = []
            for offset in range(3):
                day = tomorrow + timedelta(days=offset)
                for label in ("Morning", "Afternoon"):
                    options.append((
                        selection_id(resident_id, "availability", draft["id"], day.isoformat(), label),
                        f"{day:%d %b} {label}",
                        "9 AM to noon" if label == "Morning" else "1 to 5 PM",
                    ))
            options.append((selection_id(resident_id, "other_time", draft["id"]), "Other time"))
            return {**_reply(text), **choices("When can you be home for a visit?", options, fallback=text)}
        role = ROLE_LABELS[draft["service_role"]]
        options = draft["technician_options"]
        if not options:
            return _reply("\n\n".join(filter(None, [
                prefix, f"There is no {role} in your society's directory right now. "
                "Reply *list* to check again or contact the society office for help.",
            ])))
        start = page * 8
        visible = options[start:start + 8]
        body = f"Choose a {role} from the society directory. The office will arrange the visit with you."
        lines = [f"Choose a {role} for your complaint. Reply with the number next to their name."]
        lines.extend(f"{index}. {employee['name']} · {employee['role']}" for index, employee in enumerate(visible, start=start + 1))
        if len(options) > 8:
            lines.append("You can also reply with the technician's name.")
        fallback = "\n\n".join(filter(None, [prefix, "\n".join(lines)]))
        if not resident_id:
            return _reply(fallback)
        rows = [
            (selection_id(resident_id, "technician", draft["id"], employee["id"]),
             employee["name"], " · ".join(filter(None, [employee["role"], employee.get("shift")])))
            for employee in visible
        ]
        if page:
            rows.append((selection_id(resident_id, "technicians", draft["id"], page - 1), "Previous page"))
        if start + 8 < len(options):
            rows.append((selection_id(resident_id, "technicians", draft["id"], page + 1), "Next page"))
        return {**_reply(fallback), **choices(body, rows, title="Choose technician", fallback=fallback, use_list=True)}

    def handle_tap(self, resident: dict, action: str, args: list[str]) -> dict:
        draft = self.load(resident)
        if not draft or not args or args[0] != draft["id"]:
            return _reply("This complaint selection expired. Send a new message to continue.")
        if action == "other_time":
            return _reply(AVAILABILITY_PROMPT)
        if action == "availability" and not draft["resident_availability"]:
            day = datetime.fromisoformat(args[1])
            hours = "9 AM to noon" if args[2] == "Morning" else "1 to 5 PM"
            return self.set_availability(draft, f"{day:%d %b %Y}, {hours} PKT")
        if action == "technicians":
            return self.prompt(draft, page=int(args[1]))
        if action == "technician" and draft["resident_availability"]:
            selected = next((op for op in draft["technician_options"] if op["id"] == args[1]), None)
            if selected:
                return self._finalize(resident, draft, selected)
        return self.prompt(draft)

    def _refresh_options(self, draft: dict, prefix: str = "") -> dict:
        rows = (
            db_service.client.table("complaint_drafts")
            .update({"technician_options": self._technicians(draft)})
            .eq("id", draft["id"]).execute().data
        )
        if not rows:
            return _reply("This complaint draft is no longer active.")
        return self.prompt(rows[0], prefix)

    def handle_selection(self, resident: dict, draft: dict, message: str) -> dict | None:
        answer = message.strip().casefold().rstrip(".!?")
        if answer in {"cancel", "mansookh karein", "منسوخ کریں"}:
            rows = db_service.client.table("complaint_drafts").delete().eq("id", draft["id"]).execute().data
            return _reply("Your complaint draft was cancelled." if rows else "This complaint draft is no longer active.")
        if not draft["resident_availability"]:
            return None
        if answer in {"list", "fehrist", "فہرست"}:
            return self._refresh_options(draft)
        options = draft["technician_options"]
        number = re.fullmatch(r"(?:option\s+)?(\d{1,9})", answer)
        if number:
            index = int(number[1]) - 1
            if not 0 <= index < len(options):
                return self.prompt(draft, "Please choose a number from the directory list.")
            selected = options[index]
        else:
            matches = [employee for employee in options if employee["name"].casefold() == answer]
            if len(matches) > 1:
                return self.prompt(draft, "More than one employee has that name. Please reply with the number.")
            if not matches:
                return None
            selected = matches[0]
        return self._finalize(resident, draft, selected)

    def _finalize(self, resident, draft, selected):
        rows = db_service.client.rpc("finalize_complaint_booking", {
            "p_draft_id": draft["id"],
            "p_resident_id": resident["id"],
            "p_society_id": resident["society_id"],
            "p_technician_id": selected["id"],
        }).execute().data
        if not rows:
            return self._refresh_options(draft, "The selected technician is no longer in the matching directory list.")
        ticket = rows[0]
        return _reply(
            f"Your complaint has been logged as *{ticket['ticket_number']}*.\n"
            f"Technician: {ticket['technician_name']}\n"
            f"Your availability: {ticket['resident_availability']}\n\n"
            "The society office can use these details to arrange the visit.",
            ticket_number=ticket["ticket_number"],
        )


complaint_booking = ComplaintBooking()

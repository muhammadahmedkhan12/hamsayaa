"""Validation and persistence shared by WhatsApp and the gate desk."""
import re
from datetime import datetime, timedelta, timezone
from secrets import randbelow

from pydantic import BaseModel, Field, field_validator
from postgrest.exceptions import APIError

from app.db.supabase import db_service


def normalize_plate(value: str) -> str:
    plate = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9 -]{1,18}[A-Z0-9]", plate):
        raise ValueError("Enter a valid vehicle registration, e.g. ABC-123")
    return plate


class ChatVisitorDetails(BaseModel):
    visitor_name: str = Field(min_length=2, max_length=100)
    visitor_cnic: str = Field(pattern=r"^Ending [0-9]{4}$")
    vehicle_plate: str | None
    validity_hours: int = Field(ge=1, le=168)

    @field_validator("visitor_name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("vehicle_plate")
    @classmethod
    def validate_plate(cls, value):
        return normalize_plate(value) if value is not None else None


class VisitorDetails(ChatVisitorDetails):
    visitor_cnic: str

    @field_validator("visitor_cnic")
    @classmethod
    def normalize_cnic(cls, value):
        digits = re.sub(r"[\s-]", "", value)
        if not re.fullmatch(r"[0-9]{13}", digits):
            raise ValueError("Enter the visitor's 13-digit CNIC")
        return f"{digits[:5]}-{digits[5:12]}-{digits[12:]}"


def issue_pass(resident: dict, details: ChatVisitorDetails) -> dict:
    if not db_service.client:
        raise RuntimeError("Database unavailable")

    now = datetime.now(timezone.utc)
    values = {
        **details.model_dump(exclude={"validity_hours", "resident_id"}),
        "society_id": resident["society_id"],
        "resident_id": resident["id"],
        "valid_from": now.isoformat(),
        "valid_until": (now + timedelta(hours=details.validity_hours)).isoformat(),
    }
    for _ in range(10):
        try:
            code = f"{randbelow(1_000_000):06d}"
            result = db_service.client.table("visitor_passes").insert({
                **values, "pass_code": code
            }).execute()
            if result.data:
                return result.data[0]
            break
        except APIError as exc:
            if exc.code != "23505" or "visitor_passes_society_code_uidx" not in exc.message:
                raise
    raise RuntimeError("Could not save a visitor pass")

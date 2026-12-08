import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.v1.endpoints.auth import _get_current_admin
from app.db.supabase import db_service
from app.services.visitor_access import VisitorDetails, issue_pass

logger = logging.getLogger(__name__)
router = APIRouter()


class VisitorPassCreate(VisitorDetails):
    resident_id: UUID


class VisitorPassVerify(BaseModel):
    pass_code: str = Field(pattern=r"^(?:[0-9]{6}|LV-[0-9]{4})$")


def pass_display(row: dict) -> dict:
    resident = row.get("residents") or {}
    return {
        **{k: v for k, v in row.items() if k not in {"residents", "visitor_cnic"}},
        "resident_name": resident.get("name"),
        "resident_unit": " ".join(filter(None, [resident.get("building"), resident.get("unit_number")])),
    }


@router.get("")
def list_visitor_passes(
    admin: dict = Depends(_get_current_admin),
    active_only: bool = Query(False),
    resident_id: UUID | None = None,
):
    if not db_service.client:
        raise HTTPException(503, "Database unavailable")
    query = db_service.client.table("visitor_passes").select(
        "id,resident_id,visitor_name,vehicle_plate,pass_code,valid_from,valid_until,"
        "revoked_at,residents(name,building,unit_number)"
    ).eq("society_id", admin["society_id"])
    if resident_id:
        query = query.eq("resident_id", str(resident_id))
    if active_only:
        now = datetime.now(timezone.utc).isoformat()
        query = query.is_("revoked_at", "null").lte("valid_from", now).gt("valid_until", now)
    rows = query.order("valid_from", desc=True).execute().data
    return {"passes": [pass_display(row) for row in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_visitor_pass(payload: VisitorPassCreate, admin: dict = Depends(_get_current_admin)):
    resident = db_service.get_resident_by_id(str(payload.resident_id))
    if not resident or resident.get("society_id") != admin["society_id"]:
        raise HTTPException(404, "Resident not found")
    try:
        created = issue_pass(resident, payload)
    except Exception:
        logger.exception("Could not create visitor pass")
        raise HTTPException(503, "Could not save the visitor pass")
    return {"status": "success", "pass": pass_display({**created, "residents": resident})}


@router.post("/verify")
def verify_visitor_pass(payload: VisitorPassVerify, admin: dict = Depends(_get_current_admin)):
    if not db_service.client:
        raise HTTPException(503, "Database unavailable")
    rows = db_service.client.table("visitor_passes").select(
        "id,visitor_name,visitor_cnic,vehicle_plate,pass_code,valid_from,valid_until,"
        "revoked_at,residents(name,building,unit_number)"
    ).eq("society_id", admin["society_id"]).eq("pass_code", payload.pass_code).order(
        "valid_until", desc=True
    ).limit(2).execute().data
    if not rows:
        return {"status": "invalid", "valid": False, "message": "No matching pass code."}
    if len(rows) > 1:
        return {"status": "invalid", "valid": False, "message": "Ask the host to issue a new pass."}
    row = rows[0]
    now = datetime.now(timezone.utc)
    if row["revoked_at"]:
        return {"status": "cancelled", "valid": False, "message": "This pass was cancelled."}
    if not datetime.fromisoformat(row["valid_from"]) <= now < datetime.fromisoformat(row["valid_until"]):
        return {"status": "expired", "valid": False, "message": "This pass is outside its validity window."}
    return {
        "status": "valid", "valid": True, "message": "Pass valid. Check the visitor's physical ID and match the available CNIC details and vehicle plate.",
        "pass_details": {**pass_display(row), "visitor_cnic": row["visitor_cnic"]},
    }


@router.delete("/{pass_id}")
def cancel_visitor_pass(pass_id: UUID, admin: dict = Depends(_get_current_admin)):
    if not db_service.client:
        raise HTTPException(503, "Database unavailable")
    rows = db_service.client.table("visitor_passes").update({
        "revoked_at": datetime.now(timezone.utc).isoformat()
    }).eq("id", str(pass_id)).eq("society_id", admin["society_id"]).is_("revoked_at", "null").execute().data
    if not rows:
        raise HTTPException(404, "Active pass not found")
    return {"status": "success"}

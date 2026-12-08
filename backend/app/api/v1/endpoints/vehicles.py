import csv
import io
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from postgrest.exceptions import APIError
from pydantic import BaseModel, field_validator

from app.api.v1.endpoints.auth import _get_current_admin
from app.db.supabase import db_service, enrich_vehicle_log
from app.services.visitor_access import normalize_plate

router = APIRouter()
MAX_IMPORT_BYTES = 256 * 1024


class VehicleLogCreate(BaseModel):
    vehicle_plate: str | None = None
    visitor_pass_id: UUID | None = None

    @field_validator("vehicle_plate")
    @classmethod
    def validate_plate(cls, value):
        return normalize_plate(value) if value is not None else None


def require_database():
    if not db_service.client:
        raise HTTPException(503, "Database unavailable")


def insert_log(values: dict) -> dict:
    try:
        rows = db_service.client.table("vehicle_logs").insert(values).execute().data
    except APIError as exc:
        if exc.code == "23514":
            raise HTTPException(409, exc.message) from exc
        raise
    if not rows:
        raise HTTPException(503, "Could not save visitor entry")
    return enrich_vehicle_log(rows[0])


@router.get("/logs")
def list_vehicle_logs(admin: dict = Depends(_get_current_admin)):
    require_database()
    return {"logs": [enrich_vehicle_log(log) for log in db_service.get_vehicle_logs(admin["society_id"])]}


@router.get("/overstays")
def list_overstays(admin: dict = Depends(_get_current_admin)):
    require_database()
    return {"overstays": db_service.get_visitor_overstays(admin["society_id"])}


@router.post("/logs", status_code=status.HTTP_201_CREATED)
def create_manual_log(payload: VehicleLogCreate, admin: dict = Depends(_get_current_admin)):
    require_database()
    values = {"society_id": admin["society_id"], "entry_time": datetime.now(timezone.utc).isoformat()}
    if payload.visitor_pass_id:
        values["visitor_pass_id"] = str(payload.visitor_pass_id)
        # Replaced by the stored pass plate by the database trigger.
        values["vehicle_plate"] = ""
    elif payload.vehicle_plate:
        values["vehicle_plate"] = payload.vehicle_plate
    else:
        raise HTTPException(422, "Enter the visitor vehicle registration")
    return {"status": "success", "log": insert_log(values)}


@router.patch("/logs/{log_id}/exit")
def mark_vehicle_exit(log_id: UUID, admin: dict = Depends(_get_current_admin)):
    require_database()
    rows = db_service.client.table("vehicle_logs").update({
        "exit_time": datetime.now(timezone.utc).isoformat()
    }).eq("id", str(log_id)).eq("society_id", admin["society_id"]).is_("exit_time", "null").execute().data
    if not rows:
        raise HTTPException(404, "Open vehicle entry not found")
    return {"status": "success", "log": enrich_vehicle_log(rows[0])}


@router.post("/logs/bulk-import")
def bulk_import_vehicle_logs(file: UploadFile = File(...), admin: dict = Depends(_get_current_admin)):
    require_database()
    content = file.file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "CSV must be 256 KB or smaller")
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        plate_column = next(
            (name for name in ("vehicle_plate", "Plate", "plate", "License Plate", "Number Plate") if name in (reader.fieldnames or [])),
            None,
        )
        if plate_column is None:
            raise HTTPException(400, "CSV must include a vehicle_plate column")
        records = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(400, "Upload a UTF-8 CSV file") from exc

    processed = 0
    skipped = []
    for row_number, row in enumerate(records, start=2):
        try:
            plate = normalize_plate(row.get(plate_column) or "")
            timestamp = row.get("entry_time") or row.get("Entry Time")
            entry = datetime.fromisoformat(timestamp) if timestamp else datetime.now(timezone.utc)
            if entry.tzinfo is None:
                raise ValueError("Entry time must include a timezone")
            insert_log({
                "society_id": admin["society_id"], "vehicle_plate": plate,
                "source": "excel_import", "entry_time": entry.isoformat(),
            })
        except ValueError as exc:
            skipped.append({"row": row_number, "reason": str(exc)})
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            skipped.append({"row": row_number, "reason": exc.detail})
        else:
            processed += 1
    return {"status": "success", "records_processed": processed, "skipped": skipped}

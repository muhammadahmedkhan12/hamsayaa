from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime, timezone, timedelta
import random
from app.db.supabase import db_service

router = APIRouter()

DEFAULT_SOCIETY_ID = "a1b2c3d4-e5f6-7890-abcd-111111111111"

class VisitorPassCreate(BaseModel):
    visitor_name: str = Field(..., min_length=2, max_length=100, example="Hamza Ali")
    visitor_cnic: str = Field(..., min_length=5, max_length=15, example="42101-9876543-1")
    vehicle_plate: Optional[str] = Field(default=None, example="ABC-123")
    validity_hours: int = Field(default=4, ge=1, le=24, description="Pass validity in hours")
    resident_id: str = Field(..., description="ID of the resident creating this pass")

class VisitorPassVerify(BaseModel):
    pass_code: str = Field(..., min_length=4, max_length=10, example="LV-4821")

def _generate_pass_code() -> str:
    """Generate a 6-character pass code like LV-4821"""
    num = random.randint(1000, 9999)
    return f"LV-{num}"

@router.get("")
async def list_visitor_passes(
    society_id: str = Query(DEFAULT_SOCIETY_ID),
    active_only: bool = Query(False),
    resident_id: Optional[str] = Query(None)
):
    """
    List all visitor passes for a society.
    Can filter by active_only (valid now) and/or resident_id.
    """
    passes = db_service.get_visitor_passes(society_id)
    
    if not passes:
        return {"passes": []}
    
    now = datetime.now(timezone.utc)
    enriched = []
    for p in passes:
        valid_from = p.get("valid_from")
        valid_until = p.get("valid_until")
        is_active = False
        if valid_from and valid_until:
            try:
                vf = datetime.fromisoformat(valid_from.replace("Z", "+00:00"))
                vu = datetime.fromisoformat(valid_until.replace("Z", "+00:00"))
                is_active = vf <= now <= vu
            except Exception:
                pass
        
        resident = p.get("residents", {}) if isinstance(p.get("residents"), dict) else {}
        
        enriched.append({
            "id": p.get("id"),
            "visitor_name": p.get("visitor_name"),
            "visitor_cnic": p.get("visitor_cnic"),
            "vehicle_plate": p.get("vehicle_plate"),
            "pass_code": p.get("pass_code"),
            "valid_from": valid_from,
            "valid_until": valid_until,
            "is_active": is_active,
            "resident_name": resident.get("name"),
            "resident_unit": f"{resident.get('building', '')} {resident.get('unit_number', '')}".strip() if resident else None,
        })
    
    if active_only:
        enriched = [p for p in enriched if p["is_active"]]
    
    if resident_id:
        enriched = [p for p in enriched if p.get("resident_id") == resident_id]
    
    return {"passes": enriched}

@router.post("", status_code=status.HTTP_201_CREATED)
async def create_visitor_pass(payload: VisitorPassCreate, society_id: str = Query(DEFAULT_SOCIETY_ID)):
    """
    Create a new visitor gate pass for an outsider/guest.
    Only for guests - NOT for residents.
    Resident provides guest details, system generates a pass code.
    """
    # Verify resident exists
    resident = db_service.get_resident_by_id(payload.resident_id)
    if not resident:
        raise HTTPException(status_code=404, detail="Resident not found")
    
    pass_code = _generate_pass_code()
    now_utc = datetime.now(timezone.utc)
    valid_from = now_utc.isoformat()
    valid_until = (now_utc + timedelta(hours=payload.validity_hours)).isoformat()
    
    pass_data = {
        "society_id": society_id,
        "resident_id": payload.resident_id,
        "visitor_name": payload.visitor_name.strip(),
        "visitor_cnic": payload.visitor_cnic.strip(),
        "vehicle_plate": payload.vehicle_plate.strip().upper() if payload.vehicle_plate else None,
        "pass_code": pass_code,
        "valid_from": valid_from,
        "valid_until": valid_until,
    }
    
    try:
        if db_service.client:
            result = db_service.client.table("visitor_passes").insert(pass_data).execute()
            if result.data:
                created = result.data[0]
                return {
                    "status": "success",
                    "message": "Visitor pass created successfully",
                    "pass": {
                        "id": created.get("id"),
                        "visitor_name": created.get("visitor_name"),
                        "visitor_cnic": created.get("visitor_cnic"),
                        "vehicle_plate": created.get("vehicle_plate"),
                        "pass_code": created.get("pass_code"),
                        "valid_from": created.get("valid_from"),
                        "valid_until": created.get("valid_until"),
                        "resident_name": resident.get("name"),
                        "resident_unit": f"{resident.get('building')} {resident.get('unit_number')}".strip(),
                    }
                }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create visitor pass: {str(e)}")
    
    raise HTTPException(status_code=500, detail="Failed to create visitor pass")

@router.post("/verify")
async def verify_visitor_pass(payload: VisitorPassVerify, society_id: str = Query(DEFAULT_SOCIETY_ID)):
    """
    Verify a visitor pass code at the gate.
    Used by gate keeper to check if pass is valid.
    Returns pass details if valid, error if invalid/expired.
    """
    if not db_service.client:
        raise HTTPException(status_code=503, detail="Database unavailable")
    
    try:
        result = db_service.client.table("visitor_passes").select("*, residents(name, building, unit_number)").eq("society_id", society_id).eq("pass_code", payload.pass_code.strip().upper()).execute()
        
        if not result.data:
            return {
                "status": "invalid",
                "message": "❌ Invalid pass code. No matching pass found.",
                "valid": False
            }
        
        pass_data = result.data[0]
        valid_from = pass_data.get("valid_from")
        valid_until = pass_data.get("valid_until")
        now = datetime.now(timezone.utc)
        
        is_valid = False
        if valid_from and valid_until:
            try:
                vf = datetime.fromisoformat(valid_from.replace("Z", "+00:00"))
                vu = datetime.fromisoformat(valid_until.replace("Z", "+00:00"))
                is_valid = vf <= now <= vu
            except Exception:
                pass
        
        resident = pass_data.get("residents", {}) if isinstance(pass_data.get("residents"), dict) else {}
        
        if not is_valid:
            return {
                "status": "expired",
                "message": "⏰ Pass code has expired or is not yet valid.",
                "valid": False,
                "pass_details": {
                    "visitor_name": pass_data.get("visitor_name"),
                    "pass_code": pass_data.get("pass_code"),
                    "valid_from": valid_from,
                    "valid_until": valid_until,
                }
            }
        
        return {
            "status": "valid",
            "message": "✅ Pass verified successfully. Entry permitted.",
            "valid": True,
            "pass_details": {
                "visitor_name": pass_data.get("visitor_name"),
                "visitor_cnic": pass_data.get("visitor_cnic"),
                "vehicle_plate": pass_data.get("vehicle_plate"),
                "pass_code": pass_data.get("pass_code"),
                "valid_from": valid_from,
                "valid_until": valid_until,
                "resident_name": resident.get("name"),
                "resident_unit": f"{resident.get('building', '')} {resident.get('unit_number', '')}".strip(),
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Verification failed: {str(e)}")

@router.delete("/{pass_id}")
async def delete_visitor_pass(pass_id: str, society_id: str = Query(DEFAULT_SOCIETY_ID)):
    """
    Cancel/delete a visitor pass.
    """
    if not db_service.client:
        raise HTTPException(status_code=503, detail="Database unavailable")
    
    try:
        result = db_service.client.table("visitor_passes").delete().eq("id", pass_id).eq("society_id", society_id).execute()
        return {"status": "success", "message": "Visitor pass cancelled"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to cancel pass: {str(e)}")

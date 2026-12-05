"""Centralized Role-Based Access Control (RBAC) policies for HOSPIQ's 7 hospital roles."""

import json
import secrets
from datetime import datetime
from typing import Dict, Any, Iterable, Optional, Set
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.models.models import User, AuditLog


ALL_STAFF_ROLES = [
    "Hospital Administrator",
    "Doctor",
    "Radiologist",
    "Pharmacist",
    "Nurse",
    "Paramedic",
]

ROLE_UPLOAD_POLICIES: Dict[str, Dict[str, Any]] = {
    "Hospital Administrator": {
        "can_upload": True,
        "can_full_sync": True,
        "allowed_extensions": {
            ".csv", ".json", ".xlsx", ".xls", ".txt", ".pdf", ".zip",
            ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp"
        },
        "allowed_departments": {
            "Laboratory", "Pharmacy", "Radiology", "Nursing",
            "Inpatient", "Appointments", "Billing", "Registration", "General", "Emergency"
        },
        "blocked_target_departments": set(),
        "description": "Full access to upload all file formats and run Master Database Auto-Sync."
    },
    "Doctor": {
        "can_upload": True,
        "can_full_sync": True,
        "allowed_extensions": {
            ".csv", ".json", ".xlsx", ".xls", ".txt", ".pdf", ".zip",
            ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp"
        },
        "allowed_departments": {
            "General", "Registration", "Laboratory", "Radiology",
            "Nursing", "Inpatient", "Appointments", "Pharmacy", "Emergency"
        },
        "blocked_target_departments": set(),
        "description": "Can upload clinical, OPD, discharge, lab, imaging, and inpatient reports and review/approve documents."
    },
    "Radiologist": {
        "can_upload": True,
        "can_full_sync": False,
        "allowed_extensions": {".pdf", ".txt", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".zip"},
        "allowed_departments": {"Radiology"},
        "blocked_target_departments": {"Pharmacy", "Billing"},
        "description": "Can upload Radiology reports (PDF, TXT, JPG/PNG, ZIP) and view patient records; cannot alter Pharmacy medications."
    },
    "Pharmacist": {
        "can_upload": True,
        "can_full_sync": False,
        "allowed_extensions": {".json", ".csv", ".xlsx", ".xls", ".zip"},
        "allowed_departments": {"Pharmacy"},
        "blocked_target_departments": {"Radiology", "Laboratory", "Billing"},
        "description": "Can upload Pharmacy medication files (JSON, CSV, XLSX) and view prescriptions; cannot alter Radiology or Lab records."
    },
    "Nurse": {
        "can_upload": True,
        "can_full_sync": False,
        "allowed_extensions": {".csv", ".xlsx", ".xls", ".txt", ".json"},
        "allowed_departments": {"Nursing", "Inpatient", "Registration"},
        "blocked_target_departments": {"Pharmacy", "Radiology", "Billing"},
        "description": "Can upload Nursing vitals (CSV, XLSX) and clinical notes; cannot approve final discharge summaries."
    },
    "Paramedic": {
        "can_upload": True,
        "can_full_sync": False,
        "allowed_extensions": {".csv", ".xlsx", ".xls", ".json", ".txt", ".pdf"},
        "allowed_departments": {"Nursing", "Inpatient", "Appointments", "Registration", "Emergency", "General"},
        "blocked_target_departments": {"Billing"},
        "description": "Can upload emergency triage vitals and encounter notes and view emergency patient summaries."
    },
    "Patient": {
        "can_upload": False,
        "can_full_sync": False,
        "allowed_extensions": set(),
        "allowed_departments": set(),
        "blocked_target_departments": {
            "Laboratory", "Pharmacy", "Radiology", "Nursing",
            "Inpatient", "Appointments", "Billing", "Registration", "General", "Emergency"
        },
        "description": "Read-only access to own Unified Patient Record and approved education/medication summaries."
    },
}


def _log_denied(
    db: Session,
    user: User,
    action: str,
    entity_type: str,
    entity_id: str,
    reason: str
) -> None:
    audit = AuditLog(
        event_id=f"EVT-RBAC-{secrets.token_hex(4).upper()}",
        user_id=user.id,
        user_role=user.role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        status="UNAUTHORIZED",
        details_json=json.dumps({"reason": reason, "role": user.role, "username": user.username}),
        timestamp=datetime.utcnow()
    )
    db.add(audit)
    db.commit()


def normalize_department_name(department: Optional[str]) -> str:
    d = (department or "General").strip().lower()
    if "pharm" in d or "med" in d and "gen" not in d:
        return "Pharmacy"
    if "rad" in d or "imag" in d or "xray" in d or "x-ray" in d or "mri" in d:
        return "Radiology"
    if "lab" in d or "path" in d or "diag" in d:
        return "Laboratory"
    if "nurs" in d or "vital" in d or "triage" in d:
        return "Nursing"
    if "inpatient" in d or "adt" in d or "disch" in d:
        return "Inpatient"
    if "appoint" in d or "opd" in d:
        return "Appointments"
    if "bill" in d:
        return "Billing"
    if "reg" in d:
        return "Registration"
    if "emerg" in d:
        return "Emergency"
    return "General"


def enforce_upload_permission(
    user: User,
    db: Session,
    department: Optional[str],
    file_ext: Optional[str] = None
) -> None:
    """Enforces per-role upload permissions for both file format and department."""
    policy = ROLE_UPLOAD_POLICIES.get(user.role, ROLE_UPLOAD_POLICIES["Patient"])
    norm_dept = normalize_department_name(department)

    if not policy["can_upload"]:
        reason = f"Role '{user.role}' is read-only and forbidden from uploading or modifying hospital records."
        _log_denied(db, user, "UNAUTHORIZED_UPLOAD_ATTEMPT", "UploadedFile", norm_dept, reason)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    if norm_dept in policy["blocked_target_departments"]:
        reason = f"Role '{user.role}' is not permitted to modify '{norm_dept}' department records."
        _log_denied(db, user, "UNAUTHORIZED_DEPARTMENT_UPLOAD", "UploadedFile", norm_dept, reason)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    allowed_depts: Set[str] = policy["allowed_departments"]
    if norm_dept not in allowed_depts:
        reason = (
            f"Role '{user.role}' cannot upload to '{norm_dept}'. "
            f"Allowed departments: {', '.join(sorted(allowed_depts))}."
        )
        _log_denied(db, user, "UNAUTHORIZED_DEPARTMENT_UPLOAD", "UploadedFile", norm_dept, reason)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

    if file_ext:
        clean_ext = file_ext.lower()
        allowed_exts: Set[str] = policy["allowed_extensions"]
        if clean_ext not in allowed_exts:
            reason = (
                f"Role '{user.role}' is not permitted to upload '{clean_ext}' files. "
                f"Allowed formats: {', '.join(sorted(allowed_exts))}."
            )
            _log_denied(db, user, "UNAUTHORIZED_FORMAT_UPLOAD", "UploadedFile", clean_ext, reason)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)


def is_record_department_allowed_for_role(user_role: str, target_department: str) -> bool:
    """Checks whether a role may insert/modify records in a specific target table."""
    policy = ROLE_UPLOAD_POLICIES.get(user_role)
    if not policy or not policy["can_upload"]:
        return False
    norm_dept = normalize_department_name(target_department)
    if norm_dept in policy["blocked_target_departments"]:
        return False
    # Allow Registration auto-creation when uploading primary department records for authorized staff
    if norm_dept == "Registration" and user_role in ALL_STAFF_ROLES:
        return True
    if user_role in ("Hospital Administrator", "Doctor"):
        return True
    return norm_dept in policy["allowed_departments"]


def filter_records_by_role_scope(records: Iterable[Dict[str, Any]], user_role: str, default_dept: str) -> list:
    """Filters extracted records so e.g. Radiologist never alters Pharmacy and Pharmacist never alters Lab/Radiology."""
    allowed = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        dept = normalize_department_name(rec.get("department") or default_dept)
        if is_record_department_allowed_for_role(user_role, dept):
            allowed.append(rec)
    return allowed

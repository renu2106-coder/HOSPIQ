import json
import re
import secrets
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Body
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models.models import (
    User, UploadedFile, Patient, RegistrationRecord, LaboratoryRecord,
    PharmacyRecord, RadiologyRecord, NursingRecord, AppointmentRecord,
    InpatientRecord, BillingRecord, UnifiedPatientRecord, DepartmentAlert
)
from backend.schemas.schemas import UploadedFileOut
from backend.security.auth import get_current_user, require_roles
from backend.security.rbac import (
    ROLE_UPLOAD_POLICIES,
    enforce_upload_permission,
    filter_records_by_role_scope,
    is_record_department_allowed_for_role,
    normalize_department_name,
)
from backend.connectors.file_parser import (
    parse_any_file, SUPPORTED_EXTENSIONS,
    normalize_document_text, parse_unstructured_text
)
from backend.skills.audit_logging_skill import log_audit_event
from backend.skills.data_normalization_skill import normalize_record_dict, normalize_date
from backend.skills.patient_matching_skill import match_patient_identity, compute_name_similarity
from backend.agents.patient_data_agent import PatientDataManagementAgent

router = APIRouter(prefix="/api/uploads", tags=["File Ingestion & Uploads"])

UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 25 * 1024 * 1024  # 25 MB


def _generate_next_canonical_patient_id(db: Session) -> str:
    """Generates next sequential canonical patient ID (e.g. P021, P022)."""
    all_pids = [row[0] for row in db.query(Patient.id).all()]
    max_num = 20
    for pid in all_pids:
        m = re.match(r'^P(\d+)$', str(pid).strip().upper())
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"P{max_num + 1:03d}"


def _enrich_existing_patient(pat: Patient, rec: Dict[str, Any], raw_rec: Dict[str, Any]) -> None:
    """Fills missing or placeholder demographic attributes on an existing patient from newly ingested data."""
    if (not pat.age) and rec.get("age") and str(rec["age"]).isdigit():
        pat.age = int(rec["age"])
    if (not pat.gender or pat.gender == "Unknown") and rec.get("gender") and rec["gender"] != "Unknown":
        pat.gender = str(rec["gender"])
    if (not pat.blood_group or pat.blood_group == "Not Documented") and rec.get("blood_group"):
        pat.blood_group = str(rec["blood_group"])
    if (not pat.allergies or pat.allergies in ("None Reported", "None")) and rec.get("allergies"):
        pat.allergies = str(rec["allergies"])
    if (not pat.chronic_conditions or pat.chronic_conditions in ("Under Evaluation", "None")) and rec.get("chronic_conditions"):
        pat.chronic_conditions = str(rec["chronic_conditions"])
    if (not pat.contact_phone or pat.contact_phone.endswith("00000")) and rec.get("contact_phone"):
        pat.contact_phone = str(rec["contact_phone"])
    if (not pat.dob or pat.dob == "1985-01-01") and rec.get("dob"):
        norm_d = normalize_date(str(rec["dob"]))
        if norm_d:
            pat.dob = norm_d
    # Replace Unknown Patient fallback name if a real name arrives later
    incoming_name = str(rec.get("full_name") or raw_rec.get("name") or "").strip()
    if incoming_name and not incoming_name.lower().startswith("unknown patient") and (pat.full_name or "").startswith("Unknown Patient"):
        parts = incoming_name.split()
        pat.first_name = parts[0][:80]
        pat.last_name = " ".join(parts[1:])[:80] if len(parts) > 1 else ""
        pat.full_name = incoming_name[:150]
    ext_ids = raw_rec.get("external_ids") or []
    if ext_ids:
        for ext in ext_ids:
            if ext and str(ext) not in (pat.address or ""):
                pat.address = f"{pat.address or 'Hospital Record'} | Ref: {ext}".strip(" |")


def _resolve_or_create_patient(
    rec: Dict[str, Any],
    raw_rec: Dict[str, Any],
    db: Session,
    target_patient_id: Optional[str] = None
) -> Tuple[str, bool]:
    """Resolves extracted metadata against existing patients (override, canonical ID, UHID, fuzzy name) or creates a new patient."""
    if target_patient_id and target_patient_id.strip():
        clean_target = target_patient_id.strip().upper()
        forced_pat = db.query(Patient).filter(Patient.id == clean_target).first()
        if forced_pat:
            _enrich_existing_patient(forced_pat, rec, raw_rec)
            return forced_pat.id, False

    raw_pid = str(raw_rec.get("patient_id") or rec.get("patient_id") or "").strip().upper()
    ext_ids = list(raw_rec.get("external_ids") or [])
    for k in ("uhid", "op_no", "reg_id", "mrn"):
        if rec.get(k) and str(rec[k]).strip().upper() not in ext_ids:
            ext_ids.append(str(rec[k]).strip().upper())

    full_name = str(raw_rec.get("name") or raw_rec.get("full_name") or rec.get("full_name") or "").strip()
    dob = rec.get("dob") or raw_rec.get("dob")
    gender = rec.get("gender") or raw_rec.get("gender")
    age = rec.get("age") or raw_rec.get("age")
    phone = rec.get("contact_phone") or raw_rec.get("phone")

    # Multi-factor identity resolution (ID, external UHID/OP/MRN, normalized fuzzy name + DOB/gender/phone)
    match_res = match_patient_identity(
        db=db,
        candidate_name=full_name,
        dob=dob,
        gender=gender,
        phone=phone,
        patient_id=raw_pid or None,
        external_ids=ext_ids,
    )
    if match_res.get("matched") and match_res.get("patient_id"):
        matched_pat = db.query(Patient).filter(Patient.id == match_res["patient_id"]).first()
        if matched_pat:
            _enrich_existing_patient(matched_pat, rec, raw_rec)
            return matched_pat.id, False

    # Secondary strict honorific-stripped fuzzy check for OCR variants without DOB
    if full_name and not full_name.lower().startswith("unknown patient") and full_name.lower() not in ("unknown", "patient"):
        clean_candidate = re.sub(r'(?i)^(mr|ms|mrs|dr)\.?\s+', '', full_name).strip()
        for p in db.query(Patient).all():
            clean_p_name = re.sub(r'(?i)^(mr|ms|mrs|dr)\.?\s+', '', p.full_name or "").strip()
            sim = compute_name_similarity(clean_candidate, clean_p_name)
            gender_ok = (not gender) or (not p.gender) or (gender == "Unknown") or (p.gender == "Unknown") or (gender.lower() == p.gender.lower())
            if sim >= 0.85 and gender_ok:
                _enrich_existing_patient(p, rec, raw_rec)
                return p.id, False

    # Create new canonical patient in SQLite
    if target_patient_id and re.match(r'^P\d{3}$', target_patient_id.strip().upper()):
        new_pid = target_patient_id.strip().upper()
    elif raw_pid and re.match(r'^P\d{3}$', raw_pid):
        new_pid = raw_pid
    else:
        new_pid = _generate_next_canonical_patient_id(db)

    id_for_unknown = raw_pid or (ext_ids[0] if ext_ids else new_pid)
    display_name = full_name if (full_name and full_name.lower() not in ("unknown", "patient")) else f"Unknown Patient ({id_for_unknown})"
    if display_name.startswith("Unknown Patient"):
        fname = "Unknown Patient"
        lname = f"({id_for_unknown})"
    else:
        clean_name_parts = re.sub(r'(?i)^(mr|ms|mrs|dr)\.?\s+', '', display_name).strip().split()
        fname = clean_name_parts[0] if clean_name_parts else "Unknown Patient"
        lname = " ".join(clean_name_parts[1:]) if len(clean_name_parts) > 1 else f"({id_for_unknown})"

    computed_age = int(age) if age and str(age).isdigit() else None
    norm_dob = normalize_date(dob) if dob else None
    if not norm_dob and computed_age:
        norm_dob = f"{datetime.utcnow().year - computed_age}-01-01"

    ext_summary = ", ".join([str(e) for e in ext_ids if e]) if ext_ids else (raw_pid or "")
    patient = Patient(
        id=new_pid,
        first_name=fname[:80],
        last_name=lname[:80],
        full_name=display_name[:150],
        dob=norm_dob or "1985-01-01",
        age=computed_age,
        gender=gender or "Unknown",
        contact_phone=rec.get("contact_phone") or rec.get("phone") or "+91-90000-00000",
        blood_group=rec.get("blood_group") or "Not Documented",
        address=f"Hospital ID Ref: {ext_summary}" if ext_summary else (rec.get("address") or "Hospital Outpatient / Digitalized Record"),
        allergies=rec.get("allergies") or "None Reported",
        chronic_conditions=rec.get("chronic_conditions") or "Under Evaluation",
        registration_date=normalize_date(rec.get("report_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
        created_at=datetime.utcnow()
    )
    db.add(patient)
    db.flush()
    return new_pid, True


def _build_patient_impact_snapshots(patient_ids: List[str], newly_created: set, db: Session) -> List[Dict[str, Any]]:
    """Builds live main-database summaries for patients updated during ingestion."""
    snapshots: List[Dict[str, Any]] = []
    for pid in patient_ids:
        pat = db.query(Patient).filter(Patient.id == pid).first()
        if not pat:
            continue
        unified = db.query(UnifiedPatientRecord).filter(UnifiedPatientRecord.patient_id == pid).first()
        open_alerts = db.query(DepartmentAlert).filter(
            DepartmentAlert.patient_id == pid,
            DepartmentAlert.status == "Open"
        ).count()
        dept_counts = {
            "Registration": db.query(RegistrationRecord).filter(RegistrationRecord.patient_id == pid).count(),
            "Laboratory": db.query(LaboratoryRecord).filter(LaboratoryRecord.patient_id == pid).count(),
            "Radiology": db.query(RadiologyRecord).filter(RadiologyRecord.patient_id == pid).count(),
            "Pharmacy": db.query(PharmacyRecord).filter(PharmacyRecord.patient_id == pid).count(),
            "Nursing": db.query(NursingRecord).filter(NursingRecord.patient_id == pid).count(),
            "Inpatient": db.query(InpatientRecord).filter(InpatientRecord.patient_id == pid).count(),
            "Appointments": db.query(AppointmentRecord).filter(AppointmentRecord.patient_id == pid).count(),
            "Billing": db.query(BillingRecord).filter(BillingRecord.patient_id == pid).count(),
        }
        snapshots.append({
            "patient_id": pat.id,
            "full_name": pat.full_name,
            "dob": pat.dob,
            "age": pat.age,
            "gender": pat.gender,
            "contact_phone": pat.contact_phone,
            "blood_group": pat.blood_group,
            "allergies": pat.allergies,
            "chronic_conditions": pat.chronic_conditions,
            "address": pat.address,
            "is_new_patient": pid in newly_created,
            "completeness_score": unified.completeness_score if unified else 0,
            "validation_status": unified.validation_status if unified else "Pending",
            "open_alerts_count": open_alerts,
            "department_counts": {k: v for k, v in dept_counts.items() if v > 0}
        })
    return snapshots


def sync_parsed_records_to_database(
    raw_records: List[Dict[str, Any]],
    department: str,
    original_filename: str,
    db: Session,
    target_patient_id: Optional[str] = None,
    user_role: Optional[str] = None,
) -> Dict[str, Any]:
    """Automated database commit across relational tables with RBAC department filtering and unified reconciliation."""
    ingested_count = 0
    affected_patients = set()
    newly_created_patients = set()
    updated_existing_patients = set()
    departments_affected = set()
    reg_logged_patients = set()
    resolved_cache: Dict[str, Tuple[str, bool]] = {}

    if user_role:
        filtered = filter_records_by_role_scope(raw_records, user_role=user_role, default_dept=department)
        if raw_records and not filtered:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user_role}' is not authorized to modify records for the detected department(s)."
            )
        raw_records = filtered

    def can_write(dept_name: str) -> bool:
        if not user_role:
            return True
        return is_record_department_allowed_for_role(user_role, dept_name)

    for raw_rec in raw_records:
        if not isinstance(raw_rec, dict):
            continue

        rec = normalize_record_dict(raw_rec)
        cache_key = f"{target_patient_id or ''}|{rec.get('patient_id') or ''}|{rec.get('full_name') or rec.get('name') or ''}"
        if cache_key in resolved_cache:
            pid, is_new = resolved_cache[cache_key]
        else:
            pid, is_new = _resolve_or_create_patient(rec, raw_rec, db, target_patient_id=target_patient_id)
            resolved_cache[cache_key] = (pid, is_new)
        affected_patients.add(pid)
        if is_new:
            newly_created_patients.add(pid)
        else:
            updated_existing_patients.add(pid)

        dept_lower = str(rec.get("department") or department or "General").lower()
        row_inserted = 0

        # 0. Embedded quantitative lab columns from wide CSV/Excel rows (e.g. 'hb', 'hemoglobin', 'glucose')
        for ilab in rec.get("_inline_labs") or []:
            if can_write("Laboratory"):
                db.add(LaboratoryRecord(
                    patient_id=pid,
                    test_name=ilab["test_name"][:120],
                    test_code=f"LAB-{re.sub(r'[^A-Z0-9]', '', ilab['test_name'].upper())[:6] or 'AUTO'}",
                    result_value=str(ilab["result_value"])[:80],
                    unit=str(ilab["unit"] or ""),
                    reference_range=ilab["reference_range"],
                    is_abnormal=bool(ilab.get("is_abnormal", False)),
                    report_date=normalize_date(rec.get("report_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                    lab_department=rec.get("lab_department") or "Clinical Pathology & Diagnostics",
                    ordering_physician=rec.get("ordering_physician") or rec.get("consultant") or "Attending Physician",
                    source_file=original_filename,
                    created_at=datetime.utcnow()
                ))
                ingested_count += 1
                row_inserted += 1
                departments_affected.add("Laboratory")

        # 1. Explicit Laboratory Record
        if can_write("Laboratory") and (rec.get("test_name") or rec.get("result_value") or ("lab" in dept_lower and not rec.get("_inline_labs"))):
            test_name = str(rec.get("test_name") or "Diagnostic Panel")
            res_val = str(rec.get("result_value") or rec.get("result") or "Normal")
            db.add(LaboratoryRecord(
                patient_id=pid,
                test_name=test_name[:120],
                test_code=rec.get("test_code") or f"LAB-{re.sub(r'[^A-Z0-9]', '', test_name.upper())[:6] or 'AUTO'}",
                result_value=res_val[:80],
                unit=str(rec.get("unit") or ""),
                reference_range=rec.get("reference_range") or "Standard Clinical Range",
                is_abnormal=bool(rec.get("is_abnormal", False)),
                report_date=normalize_date(rec.get("report_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                lab_department=rec.get("lab_department") or "Clinical Pathology & Diagnostics",
                ordering_physician=rec.get("ordering_physician") or rec.get("consultant") or "Attending Physician",
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Laboratory")

        # 2. Pharmacy Record
        if can_write("Pharmacy") and (rec.get("medicine_name") or rec.get("medication") or "pharm" in dept_lower):
            med_name = str(rec.get("medicine_name") or rec.get("medication") or "Medication")
            db.add(PharmacyRecord(
                patient_id=pid,
                medicine_name=med_name[:120],
                strength=str(rec.get("strength") or "Standard"),
                dosage=str(rec.get("dosage") or "1 tablet"),
                frequency=str(rec.get("frequency") or "Daily"),
                duration=str(rec.get("duration") or "7 days"),
                route=str(rec.get("route") or "Oral"),
                prescription_date=normalize_date(rec.get("prescription_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                prescribing_doctor=rec.get("prescribing_doctor") or rec.get("consultant") or "Attending Physician",
                status=str(rec.get("status") or "Active"),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Pharmacy")

        # 3. Radiology Record
        if can_write("Radiology") and (rec.get("imaging_type") or rec.get("report_findings") or rec.get("impression") or "rad" in dept_lower):
            imp_str = str(rec.get("impression") or "See radiology report for clinical correlation.")
            rad_entry = RadiologyRecord(
                patient_id=pid,
                imaging_type=str(rec.get("imaging_type") or "Diagnostic Imaging")[:120],
                body_part=str(rec.get("body_part") or "Specified Region")[:80],
                report_findings=str(rec.get("report_findings") or rec.get("findings") or "Diagnostic imaging performed."),
                impression=imp_str,
                report_date=normalize_date(rec.get("report_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                radiologist_name=str(rec.get("radiologist_name") or rec.get("consultant") or "Consultant Radiologist")[:120],
                source_file=original_filename,
                created_at=datetime.utcnow()
            )
            db.add(rad_entry)
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Radiology")

            pat_obj = db.query(Patient).filter(Patient.id == pid).first()
            if pat_obj and (not pat_obj.chronic_conditions or pat_obj.chronic_conditions == "Under Evaluation"):
                pat_obj.chronic_conditions = f"{rad_entry.imaging_type}: {imp_str}"[:250]

        # 4. Nursing / Emergency Vitals Record
        if can_write("Nursing") and (rec.get("vital_bp") or rec.get("vital_pulse") or rec.get("vital_temp") or rec.get("vital_spo2") or "nurs" in dept_lower or "emerg" in dept_lower or (rec.get("nurse_notes") and row_inserted == 0 and "reg" not in dept_lower)):
            def _to_int(v, default):
                try:
                    return int(float(str(v).strip()))
                except Exception:
                    return default
            def _to_float(v, default):
                try:
                    return float(str(v).strip())
                except Exception:
                    return default

            db.add(NursingRecord(
                patient_id=pid,
                vital_bp=str(rec.get("vital_bp") or "120/80"),
                vital_pulse=_to_int(rec.get("vital_pulse"), 74),
                vital_temp=_to_float(rec.get("vital_temp"), 98.6),
                vital_resp_rate=_to_int(rec.get("vital_resp_rate"), 16),
                vital_spo2=_to_int(rec.get("vital_spo2"), 98),
                nurse_notes=str(rec.get("nurse_notes") or rec.get("chronic_conditions") or "Clinical vitals and notes recorded."),
                recorded_at=normalize_date(rec.get("recorded_at") or rec.get("date") or rec.get("report_date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                nurse_name=str(rec.get("nurse_name") or "Clinical Staff"),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Nursing")

        # 5. Inpatient Record
        if can_write("Inpatient") and (rec.get("admission_date") or "inpatient" in dept_lower):
            db.add(InpatientRecord(
                patient_id=pid,
                admission_date=normalize_date(rec.get("admission_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                discharge_date=normalize_date(rec.get("discharge_date")),
                ward=str(rec.get("ward") or "General Ward"),
                bed_number=str(rec.get("bed_number") or "B-101"),
                admission_diagnosis=str(rec.get("admission_diagnosis") or rec.get("chronic_conditions") or "Clinical Evaluation"),
                discharge_diagnosis=str(rec.get("discharge_diagnosis") or "Under Review"),
                attending_physician=str(rec.get("attending_physician") or rec.get("consultant") or "Staff Physician"),
                discharge_status=str(rec.get("discharge_status") or "Recovered"),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Inpatient")

        # 6. Appointments
        if can_write("Appointments") and (rec.get("appointment_date") or rec.get("reason_for_visit") or "appoint" in dept_lower):
            db.add(AppointmentRecord(
                patient_id=pid,
                appointment_date=normalize_date(rec.get("appointment_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                appointment_time=str(rec.get("appointment_time") or "09:00 AM"),
                department=str(rec.get("department") or "General Medicine"),
                doctor=str(rec.get("doctor") or rec.get("consultant") or "Attending Physician"),
                reason_for_visit=str(rec.get("reason_for_visit") or "Routine consultation"),
                appointment_status=str(rec.get("appointment_status") or "Completed"),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Appointments")

        # 7. Billing
        if can_write("Billing") and (rec.get("bill_id") or "bill" in dept_lower):
            bid = str(rec.get("bill_id") or f"BILL-{pid}-{secrets.token_hex(3).upper()}")
            db.add(BillingRecord(
                patient_id=pid,
                bill_id=bid,
                service=str(rec.get("service") or "Hospital Service Consultation"),
                amount=float(rec.get("amount") or 150.0),
                payment_status=str(rec.get("payment_status") or "Paid"),
                billing_date=normalize_date(rec.get("billing_date") or rec.get("date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            ingested_count += 1
            row_inserted += 1
            departments_affected.add("Billing")

        # 8. Registration / General Clinical Intake Fallback (ensures no demographic/clinical row ends as 0 ingested)
        if "reg" in dept_lower or "registration" in dept_lower or raw_rec.get("external_ids") or row_inserted == 0:
            ext_tag = ", ".join([str(x) for x in (raw_rec.get("external_ids") or [])])
            pat_obj = db.query(Patient).filter(Patient.id == pid).first()
            reg_name = str(rec.get("full_name") or rec.get("name") or (pat_obj.full_name if pat_obj else f"Unknown Patient ({pid})"))
            addr_val = str(rec.get("address") or (f"Hospital Digitalized Intake (Ref ID: {ext_tag})" if ext_tag else "Hospital Digitalized Intake"))
            db.add(RegistrationRecord(
                patient_id=pid,
                name=reg_name[:180],
                dob=normalize_date(rec.get("dob")),
                gender=rec.get("gender"),
                registration_date=normalize_date(rec.get("registration_date") or rec.get("date") or rec.get("report_date")) or datetime.utcnow().strftime("%Y-%m-%d"),
                contact_number=rec.get("contact_phone") or rec.get("contact_number") or rec.get("phone") or "+91-90000-00000",
                address=addr_val,
                raw_data_json=json.dumps({"external_ids": raw_rec.get("external_ids") or [], "department": department, "notes": rec.get("chronic_conditions") or ""}),
                source_file=original_filename,
                created_at=datetime.utcnow()
            ))
            reg_logged_patients.add(pid)
            ingested_count += 1
            departments_affected.add("Registration")

    # Guarantee an initial RegistrationRecord for every newly created patient
    for new_pid in newly_created_patients:
        if new_pid not in reg_logged_patients and db.query(RegistrationRecord).filter(RegistrationRecord.patient_id == new_pid).count() == 0:
            new_pat = db.query(Patient).filter(Patient.id == new_pid).first()
            if new_pat:
                db.add(RegistrationRecord(
                    patient_id=new_pid,
                    name=new_pat.full_name,
                    dob=new_pat.dob,
                    gender=new_pat.gender,
                    registration_date=new_pat.registration_date,
                    contact_number=new_pat.contact_phone,
                    address=new_pat.address,
                    raw_data_json=json.dumps({"auto_registered_from": original_filename}),
                    source_file=original_filename,
                    created_at=datetime.utcnow()
                ))
                departments_affected.add("Registration")

    db.commit()

    agent = PatientDataManagementAgent(db)
    reconciled_patients = []
    for pat_id in affected_patients:
        res = agent.consolidate_unified_record(pat_id)
        if "error" not in res:
            reconciled_patients.append(pat_id)

    patient_details = _build_patient_impact_snapshots(list(affected_patients), newly_created_patients, db)

    return {
        "success": True,
        "records_ingested": ingested_count,
        "records_inserted": ingested_count,
        "patients_updated_count": len(updated_existing_patients),
        "patients_created_count": len(newly_created_patients),
        "patients_affected": list(affected_patients),
        "newly_created_patients": list(newly_created_patients),
        "patients_reconciled": reconciled_patients,
        "departments_affected": list(departments_affected),
        "patient_details": patient_details
    }


def sync_file_records_to_database(
    file_path: str,
    department: str,
    original_filename: str,
    db: Session,
    target_patient_id: Optional[str] = None,
    user_role: Optional[str] = None,
) -> Dict[str, Any]:
    """Parses a file on disk and runs automated SQLite database synchronization."""
    parse_result = parse_any_file(file_path, department=department)
    if not parse_result.get("success"):
        return {"success": False, "error": parse_result.get("error", "Failed to parse file")}

    records = parse_result.get("records", [])
    if not records:
        return {
            "success": True,
            "records_ingested": 0,
            "records_inserted": 0,
            "patients_affected": [],
            "patients_reconciled": [],
            "departments_affected": [],
            "patient_details": [],
            "note": parse_result.get("extracted_text", "No structured entities detected.")
        }

    return sync_parsed_records_to_database(
        records,
        department,
        original_filename,
        db,
        target_patient_id=target_patient_id,
        user_role=user_role,
    )


def _enrich_upload_out(record: UploadedFile, db: Session, sync_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Serializes UploadedFile row along with matched patient demographics and uploader identity."""
    pat_name = None
    pat_age = None
    pat_gender = None
    pat_dob = None
    pat_phone = None
    pat_blood = None
    pat_address = None
    if record.patient_id_matched:
        pat = db.query(Patient).filter(Patient.id == record.patient_id_matched).first()
        if pat:
            pat_name = pat.full_name
            pat_age = pat.age
            pat_gender = pat.gender
            pat_dob = pat.dob
            pat_phone = pat.contact_phone
            pat_blood = pat.blood_group
            pat_address = pat.address

    uploader_name = None
    uploader_username = None
    uploader_role = None
    if record.uploaded_by_user_id:
        uploader = db.query(User).filter(User.id == record.uploaded_by_user_id).first()
        if uploader:
            uploader_name = uploader.full_name
            uploader_username = uploader.username
            uploader_role = uploader.role

    return {
        "id": record.id,
        "original_filename": record.original_filename,
        "stored_filename": record.stored_filename,
        "file_type": record.file_type,
        "file_size": record.file_size,
        "source_department": record.source_department,
        "upload_status": record.upload_status,
        "extraction_status": record.extraction_status,
        "validation_status": record.validation_status,
        "extracted_text": record.extracted_text,
        "patient_id_matched": record.patient_id_matched,
        "matched_patient_name": pat_name,
        "matched_patient_age": pat_age,
        "matched_patient_gender": pat_gender,
        "matched_patient_dob": pat_dob,
        "matched_patient_phone": pat_phone,
        "matched_patient_blood_group": pat_blood,
        "matched_patient_address": pat_address,
        "uploaded_by_name": uploader_name,
        "uploaded_by_username": uploader_username,
        "uploaded_by_role": uploader_role,
        "record_count": record.record_count,
        "sync_summary": sync_summary,
        "error_message": record.error_message,
        "uploaded_at": record.uploaded_at,
    }


@router.get("/permissions")
def get_upload_permissions(current_user: User = Depends(get_current_user)) -> Dict[str, Any]:
    """Returns RBAC upload capabilities, allowed departments, and permitted file types for the signed-in role."""
    policy = ROLE_UPLOAD_POLICIES.get(current_user.role, ROLE_UPLOAD_POLICIES["Patient"])
    return {
        "role": current_user.role,
        "can_upload": policy["can_upload"],
        "can_full_sync": policy["can_full_sync"],
        "allowed_extensions": sorted(policy["allowed_extensions"]),
        "allowed_departments": sorted(policy["allowed_departments"]),
        "blocked_target_departments": sorted(policy["blocked_target_departments"]),
        "description": policy["description"],
    }


@router.post("/ingest-text")
def ingest_digitalized_report_text(
    payload: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Accepts digitalized or OCR-copied text from any report, enforces role permissions, and syncs to SQLite."""
    raw_text = str(payload.get("text") or "").strip()
    department = str(payload.get("department") or "General")
    enforce_upload_permission(current_user, db, department=department, file_ext=".txt")

    target_pid = (payload.get("target_patient_id") or "").strip().upper() or None
    filename = str(payload.get("filename") or f"digitalized_report_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.txt")

    if not raw_text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Report text cannot be empty.")

    normalized_text = normalize_document_text(raw_text)
    extracted_records = parse_unstructured_text(normalized_text, department=department, filename_hint=filename)

    if not extracted_records:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not identify clinical fields or patient info. Include headers like Patient Name, Patient Id/UHID, Lab values, Vitals, or Findings."
        )

    sync_summary = sync_parsed_records_to_database(
        extracted_records,
        department,
        filename,
        db,
        target_patient_id=target_pid,
        user_role=current_user.role,
    )
    matched_pid = (sync_summary.get("patients_affected") or [None])[0]

    timestamp_prefix = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    safe_token = secrets.token_hex(4)
    stored_filename = f"{timestamp_prefix}_{safe_token}_{Path(filename).name}"
    target_path = UPLOAD_DIR / stored_filename
    with open(target_path, "w", encoding="utf-8") as f:
        f.write(normalized_text)

    uploaded_record = UploadedFile(
        original_filename=filename,
        stored_filename=stored_filename,
        file_type="txt",
        file_size=len(normalized_text.encode("utf-8")),
        source_department=", ".join(sync_summary.get("departments_affected") or [department]),
        upload_status="Completed",
        extraction_status="Extracted",
        validation_status="Synced & Reconciled",
        extracted_text=normalized_text[:4000],
        patient_id_matched=matched_pid,
        record_count=sync_summary.get("records_ingested", 0),
        uploaded_by_user_id=current_user.id,
        uploaded_at=datetime.utcnow()
    )
    db.add(uploaded_record)
    db.commit()
    db.refresh(uploaded_record)

    log_audit_event(
        db=db,
        action="DIGITALIZED_TEXT_INGESTED_AND_SYNCED",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="UploadedFile",
        entity_id=str(uploaded_record.id),
        status="SUCCESS",
        details={
            "filename": filename,
            "matched_patient_id": matched_pid,
            "records_ingested": sync_summary.get("records_ingested", 0),
            "departments": sync_summary.get("departments_affected", [])
        }
    )

    return {
        "success": True,
        "uploaded_file_id": uploaded_record.id,
        "uploaded_file": _enrich_upload_out(uploaded_record, db, sync_summary=sync_summary),
        "matched_patient_id": matched_pid,
        "normalized_text": normalized_text,
        "sync_summary": sync_summary
    }


@router.post("/{file_id}/link-and-sync")
def link_scan_and_sync_to_database(
    file_id: int,
    payload: Dict[str, Any] = Body(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Attaches patient metadata & clinical report text to an uploaded file and syncs it into SQLite."""
    record = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file record not found.")

    department = str(payload.get("department") or record.source_department or "General")
    enforce_upload_permission(current_user, db, department=department)

    clinical_text = str(payload.get("clinical_text") or "").strip()
    target_pid = (payload.get("target_patient_id") or "").strip().upper() or None
    patient_name = str(payload.get("patient_name") or "").strip()

    header_lines = []
    if target_pid:
        header_lines.append(f"Patient ID : {target_pid}")
    if patient_name:
        header_lines.append(f"Patient Name : {patient_name}")
    combined_text = "\n".join(header_lines + ([clinical_text] if clinical_text else []))

    extracted_records = parse_unstructured_text(
        normalize_document_text(combined_text),
        department=department,
        filename_hint=record.original_filename
    ) if combined_text else []

    if not extracted_records and (target_pid or patient_name):
        extracted_records = [{
            "department": department,
            "patient_id": target_pid,
            "full_name": patient_name or (f"Unknown Patient ({target_pid})" if target_pid else None),
            "report_findings": clinical_text or f"Scanned report attached: {record.original_filename}",
            "impression": "Attached clinical scan synced into hospital database.",
            "date": datetime.utcnow().strftime("%Y-%m-%d")
        }]

    if not extracted_records:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a Patient ID/Name or clinical findings text to sync this upload to the main database."
        )

    sync_summary = sync_parsed_records_to_database(
        raw_records=extracted_records,
        department=department,
        original_filename=record.original_filename,
        db=db,
        target_patient_id=target_pid,
        user_role=current_user.role,
    )
    matched_pid = (sync_summary.get("patients_affected") or [target_pid])[0]

    record.patient_id_matched = matched_pid
    record.record_count = sync_summary.get("records_ingested", 0)
    record.validation_status = "Synced & Reconciled"
    record.extraction_status = "Extracted"
    if clinical_text:
        record.extracted_text = normalize_document_text(combined_text)[:4000]
    db.commit()

    log_audit_event(
        db=db,
        action="UPLOADED_FILE_LINKED_AND_SYNCED",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="UploadedFile",
        entity_id=str(record.id),
        status="SUCCESS",
        details=sync_summary
    )

    return {
        "success": True,
        "matched_patient_id": matched_pid,
        "sync_summary": sync_summary
    }


@router.post("", response_model=UploadedFileOut)
async def upload_and_process_file(
    file: UploadFile = File(...),
    department: Optional[str] = Form("General"),
    auto_sync: Optional[bool] = Form(True),
    target_patient_id: Optional[str] = Form(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Universal hospital file upload endpoint with strict 7-role RBAC and live SQLite synchronization."""
    original_filename = file.filename or "unknown_file"
    file_ext = Path(original_filename).suffix.lower()

    if file_ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format '{file_ext}'. Supported formats: CSV, JSON, XLSX, XLS, TXT, PDF, ZIP, JPG, PNG, TIFF, WEBP."
        )

    # Enforce strict RBAC per role before touching filesystem/database
    enforce_upload_permission(current_user, db, department=department, file_ext=file_ext)

    contents = await file.read()
    file_size = len(contents)
    if file_size > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of 25MB (Size: {file_size / (1024*1024):.1f} MB)."
        )

    timestamp_prefix = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    safe_token = secrets.token_hex(4)
    stored_filename = f"{timestamp_prefix}_{safe_token}_{Path(original_filename).name}"
    target_path = UPLOAD_DIR / stored_filename

    with open(target_path, "wb") as f:
        f.write(contents)

    parse_result = parse_any_file(str(target_path), department=department)
    clean_target_pid = target_patient_id.strip().upper() if target_patient_id and target_patient_id.strip() else None

    records_to_sync = list(parse_result.get("records") or [])
    if auto_sync and not records_to_sync and parse_result["success"]:
        auto_ref = clean_target_pid or f"SCAN-{safe_token[:4].upper()}"
        records_to_sync = [{
            "department": department or "Radiology",
            "patient_id": clean_target_pid,
            "full_name": None if clean_target_pid else f"Unknown Patient ({auto_ref})",
            "imaging_type": f"Uploaded {file_ext.upper().strip('.')} Scan",
            "report_findings": parse_result.get("extracted_text") or f"Digitalized scan uploaded ({original_filename}).",
            "impression": "Attached to patient record; add clinical impression notes if needed.",
            "date": datetime.utcnow().strftime("%Y-%m-%d")
        }]

    extraction_status = "Extracted" if parse_result["success"] and len(records_to_sync) > 0 else ("Scanned / OCR Needed" if parse_result["success"] else "Failed")
    sync_summary = None
    matched_pid = clean_target_pid or parse_result.get("matched_patient_id")

    if auto_sync and parse_result["success"] and records_to_sync:
        sync_summary = sync_parsed_records_to_database(
            raw_records=records_to_sync,
            department=department or "General",
            original_filename=original_filename,
            db=db,
            target_patient_id=clean_target_pid,
            user_role=current_user.role,
        )
        if sync_summary.get("patients_affected"):
            matched_pid = sync_summary["patients_affected"][0]

    val_status = "Synced & Reconciled" if (sync_summary and sync_summary.get("records_ingested", 0) > 0) else ("Pending Text / OCR" if parse_result["success"] else "Failed")
    error_msg = parse_result.get("error") if not parse_result["success"] else None

    uploaded_record = UploadedFile(
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_type=file_ext.replace(".", ""),
        file_size=file_size,
        source_department=department,
        upload_status="Completed",
        extraction_status=extraction_status,
        validation_status=val_status,
        extracted_text=parse_result.get("extracted_text", "")[:4000],
        patient_id_matched=matched_pid,
        record_count=(sync_summary.get("records_ingested") if sync_summary else len(records_to_sync)) or 0,
        error_message=error_msg,
        uploaded_by_user_id=current_user.id,
        uploaded_at=datetime.utcnow()
    )
    db.add(uploaded_record)
    db.commit()
    db.refresh(uploaded_record)

    log_audit_event(
        db=db,
        action="FILE_UPLOADED_AND_DATABASE_SYNCED" if (sync_summary and sync_summary.get("records_ingested", 0) > 0) else "FILE_UPLOADED",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="UploadedFile",
        entity_id=str(uploaded_record.id),
        status="SUCCESS" if parse_result["success"] else "WARNING",
        details={
            "filename": original_filename,
            "department": department,
            "records_found": uploaded_record.record_count,
            "matched_patient": matched_pid,
            "auto_synced": bool(auto_sync),
            "sync_summary": sync_summary
        }
    )

    return _enrich_upload_out(uploaded_record, db, sync_summary=sync_summary)


@router.post("/{file_id}/auto-sync")
def auto_sync_uploaded_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Automates normalization, SQLite database insertion, and unified reconciliation for an uploaded file."""
    record = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded file record not found.")

    enforce_upload_permission(current_user, db, department=record.source_department or "General")

    file_path = UPLOAD_DIR / record.stored_filename
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Underlying file not found on disk.")

    sync_result = sync_file_records_to_database(
        file_path=str(file_path),
        department=record.source_department or "General",
        original_filename=record.original_filename,
        db=db,
        target_patient_id=record.patient_id_matched,
        user_role=current_user.role,
    )

    if sync_result.get("patients_affected"):
        record.patient_id_matched = sync_result["patients_affected"][0]
    record.record_count = sync_result.get("records_ingested", 0) or record.record_count
    record.validation_status = "Synced & Reconciled" if sync_result.get("records_ingested", 0) > 0 else "Pending Text / OCR"
    db.commit()

    log_audit_event(
        db=db,
        action="DATABASE_AUTOMATED_SYNC",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="UploadedFile",
        entity_id=str(record.id),
        status="SUCCESS" if sync_result.get("success") else "FAILED",
        details=sync_result
    )

    return sync_result


@router.post("/auto-sync-all")
def auto_sync_all_files(
    current_user: User = Depends(require_roles(["Hospital Administrator", "Doctor"])),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Automates full hospital database update across all uploaded department files (Admin / Doctor)."""
    files = db.query(UploadedFile).all()
    total_records = 0
    synced_files = 0
    all_affected_patients = set()

    for f in files:
        fpath = UPLOAD_DIR / f.stored_filename
        if fpath.exists():
            res = sync_file_records_to_database(
                file_path=str(fpath),
                department=f.source_department or "General",
                original_filename=f.original_filename,
                db=db,
                target_patient_id=f.patient_id_matched,
                user_role=current_user.role,
            )
            if res.get("success") and res.get("records_ingested", 0) > 0:
                synced_files += 1
                total_records += res.get("records_ingested", 0)
                all_affected_patients.update(res.get("patients_affected", []))
                if res.get("patients_affected"):
                    f.patient_id_matched = res["patients_affected"][0]
                f.record_count = res.get("records_ingested", 0) or f.record_count
                f.validation_status = "Synced & Reconciled"

    db.commit()

    log_audit_event(
        db=db,
        action="DATABASE_FULL_AUTOMATED_SYNC",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="HospitalDatabase",
        entity_id="ALL",
        status="SUCCESS",
        details={
            "synced_files": synced_files,
            "total_records_ingested": total_records,
            "patients_reconciled": list(all_affected_patients)
        }
    )

    return {
        "success": True,
        "files_synced": synced_files,
        "total_records_ingested": total_records,
        "patients_reconciled": list(all_affected_patients)
    }


@router.get("/{file_id}/normalized-text")
def get_file_normalized_text(
    file_id: int,
    reparse: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Returns normalized text, uploader identity, and live main-database patient details for an uploaded file."""
    if current_user.role == "Patient":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patients cannot inspect raw ingestion files.")

    record = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")

    file_path = UPLOAD_DIR / record.stored_filename
    heavy_format = (record.file_type or "").lower() in ("pdf", "jpg", "jpeg", "png", "tiff", "tif", "webp", "zip", "image")
    parsed: Dict[str, Any] = {"records": [], "extracted_text": record.extracted_text or ""}
    if file_path.exists() and (reparse or not heavy_format or not record.extracted_text):
        parsed = parse_any_file(str(file_path), department=record.source_department)

    affected_pids: List[str] = []
    if record.patient_id_matched:
        affected_pids.append(record.patient_id_matched)
    elif parsed.get("matched_patient_id"):
        affected_pids.append(parsed["matched_patient_id"])
    for r in parsed.get("records", []):
        if isinstance(r, dict) and r.get("patient_id"):
            p_cand = str(r["patient_id"]).strip().upper()
            if db.query(Patient).filter(Patient.id == p_cand).first() and p_cand not in affected_pids:
                affected_pids.append(p_cand)

    patient_details = _build_patient_impact_snapshots(affected_pids, set(), db)
    uploader = db.query(User).filter(User.id == record.uploaded_by_user_id).first() if record.uploaded_by_user_id else None

    return {
        "file_id": file_id,
        "filename": record.original_filename,
        "file_type": record.file_type,
        "department": record.source_department,
        "matched_patient_id": record.patient_id_matched or parsed.get("matched_patient_id"),
        "uploaded_by_name": uploader.full_name if uploader else None,
        "uploaded_by_username": uploader.username if uploader else None,
        "uploaded_by_role": uploader.role if uploader else None,
        "uploaded_at": record.uploaded_at,
        "normalized_text": parsed.get("extracted_text") or record.extracted_text or "",
        "structured_records": parsed.get("records", []),
        "patient_details": patient_details
    }


@router.get("", response_model=List[UploadedFileOut])
def list_uploaded_files(
    department: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Lists files ingested into the platform along with matched patient demographics."""
    if current_user.role == "Patient":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patients cannot view raw file uploads.")

    q = db.query(UploadedFile)
    if department:
        q = q.filter(UploadedFile.source_department == department)
    rows = q.order_by(UploadedFile.uploaded_at.desc()).all()
    return [_enrich_upload_out(r, db) for r in rows]

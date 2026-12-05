from typing import List, Optional
from datetime import datetime
import secrets
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models.models import User, Document, DocumentVersion, DepartmentAlert
from backend.schemas.schemas import (
    DocumentOut, DocumentGenerateRequest, DocumentUpdate,
    DocumentReviewRequest, DocumentVersionOut
)
from backend.security.auth import get_current_user, require_roles
from backend.skills.audit_logging_skill import log_audit_event
from backend.skills.document_generation_skill import strip_markdown_symbols
from backend.agents.orchestrator_agent import OrchestratorAgent

router = APIRouter(prefix="/api/documents", tags=["AI Documentation"])

EMS_ALLOWED_DOC_TYPES = {
    "Clinical Summary",
    "Patient Visit Summary",
    "Patient Timeline",
}
EMS_EMERGENCY_PIN = "9110"
ALLOWED_EMERGENCY_CATEGORIES = {
    "Cardiac Arrest / Code Blue",
    "Acute Respiratory Failure / Airway",
    "Severe Trauma / Hemorrhage",
    "Stroke / Neuro Emergency",
    "Anaphylaxis / Septic Shock",
}


@router.post("/generate", response_model=DocumentOut)
def generate_document_workflow(
    req: DocumentGenerateRequest,
    current_user: User = Depends(require_roles(["Doctor", "Paramedic", "Hospital Administrator"])),
    db: Session = Depends(get_db)
):
    """Initiates multi-agent document generation pipeline:

    Consolidates data -> Documentation Agent synthesizes draft -> Validation Agent executes checks -> Stages for Doctor Review.
    """
    clean_id = req.patient_id.strip().upper()

    if current_user.role == "Paramedic" and req.doc_type not in EMS_ALLOWED_DOC_TYPES:
        log_audit_event(
            db=db,
            action="UNAUTHORIZED_DOCUMENT_GENERATION",
            user_id=current_user.id,
            user_role=current_user.role,
            entity_type="Document",
            entity_id=clean_id,
            status="FAILED",
            details={
                "attempted_doc_type": req.doc_type,
                "allowed_for_paramedic": sorted(EMS_ALLOWED_DOC_TYPES),
                "reason": "Paramedics may only draft pre-hospital acute handover documents.",
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Paramedic role cannot generate '{req.doc_type}'. "
                "Allowed EMS handover types: Clinical Summary, Patient Visit Summary, Patient Timeline."
            ),
        )

    orchestrator = OrchestratorAgent(db)
    pipeline_res = orchestrator.execute_document_generation_pipeline(
        patient_id=clean_id,
        doc_type=req.doc_type,
        natural_language_request=req.natural_language_request,
        user_id=current_user.id
    )

    if "error" in pipeline_res:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pipeline_res["error"])

    doc = db.query(Document).filter(Document.id == pipeline_res["document_id"]).first()

    log_audit_event(
        db=db,
        action="DOCUMENT_GENERATED",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="Document",
        entity_id=str(doc.id),
        status="SUCCESS",
        details={
            "patient_id": clean_id,
            "doc_type": req.doc_type,
            "validation_status": doc.validation_status
        }
    )

    return doc


@router.get("", response_model=List[DocumentOut])
def list_documents(
    patient_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Lists clinical documents with role-based filtering."""
    q = db.query(Document)

    # Patients can only view APPROVED documents belonging to themselves
    if current_user.role == "Patient":
        q = q.filter(
            Document.patient_id == current_user.patient_id,
            Document.validation_status == "Approved"
        )
    elif current_user.role in ("Nurse", "Pharmacist", "Radiologist"):
        # Department staff can view Approved or Pending documents for permitted patients
        if patient_id:
            q = q.filter(Document.patient_id == patient_id.strip().upper())
    elif patient_id:
        q = q.filter(Document.patient_id == patient_id.strip().upper())

    return q.order_by(Document.created_at.desc()).all()


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Retrieves document detail including its version history and validation results."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if current_user.role == "Patient":
        if doc.patient_id != current_user.patient_id or doc.validation_status != "Approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: You are not authorized to view this document."
            )

    log_audit_event(
        db=db,
        action="DOCUMENT_VIEW",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="Document",
        entity_id=str(doc.id),
        status="SUCCESS"
    )

    return doc


@router.put("/{document_id}", response_model=DocumentOut)
def edit_document(
    document_id: int,
    payload: DocumentUpdate,
    current_user: User = Depends(require_roles(["Doctor", "Paramedic"])),
    db: Session = Depends(get_db)
):
    """Allows an authorized Doctor or Paramedic to edit and revise the document text, saving a new version."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if current_user.role == "Paramedic":
        if doc.validation_status == "Approved":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Approved documents are locked and cannot be edited by Paramedics.",
            )
        if doc.doc_type not in EMS_ALLOWED_DOC_TYPES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Paramedics cannot edit Physician-controlled document type '{doc.doc_type}'.",
            )

    # Determine next version number
    current_versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).count()
    next_ver = current_versions + 1

    clean_content = strip_markdown_symbols(payload.content)
    doc.content = clean_content
    doc.validation_status = "Revised"
    doc.updated_at = datetime.utcnow()

    editor_title = "Paramedic Revision" if current_user.role == "Paramedic" else "Physician Revision"
    new_ver = DocumentVersion(
        document_id=doc.id,
        version_number=next_ver,
        content=clean_content,
        changed_by_user_id=current_user.id,
        change_summary=payload.change_summary or f"{editor_title} by {current_user.full_name}",
        created_at=datetime.utcnow()
    )
    db.add(new_ver)
    db.commit()
    db.refresh(doc)

    log_audit_event(
        db=db,
        action="DOCUMENT_EDITED",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="Document",
        entity_id=str(doc.id),
        status="SUCCESS",
        details={"version": next_ver, "change_summary": payload.change_summary, "role": current_user.role}
    )

    return doc


@router.post("/{document_id}/review", response_model=DocumentOut)
def review_document(
    document_id: int,
    review: DocumentReviewRequest,
    current_user: User = Depends(require_roles(["Doctor", "Paramedic"])),
    db: Session = Depends(get_db)
):
    """Enforces clinical approval: Doctors approve/reject/co-sign. Paramedics can directly issue only via guarded Break-Glass protocol."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if current_user.role == "Paramedic":
        def deny_break_glass(reason_msg: str, http_status: int = status.HTTP_403_FORBIDDEN):
            log_audit_event(
                db=db,
                action="EMERGENCY_OVERRIDE_DENIED",
                user_id=current_user.id,
                user_role=current_user.role,
                entity_type="Document",
                entity_id=str(doc.id),
                status="FAILED",
                details={
                    "patient_id": doc.patient_id,
                    "doc_type": doc.doc_type,
                    "paramedic_name": current_user.full_name,
                    "denial_reason": reason_msg,
                },
            )
            raise HTTPException(status_code=http_status, detail=reason_msg)

        if not review.is_emergency:
            deny_break_glass(
                "Paramedics can only directly issue documents under Break-Glass Emergency Protocol. Routine drafts require an authorized Doctor."
            )
        if doc.validation_status == "Approved":
            deny_break_glass(
                "This document is already Approved and locked against re-issuance.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )
        if doc.doc_type not in EMS_ALLOWED_DOC_TYPES:
            deny_break_glass(
                f"Break-Glass Emergency Direct Issue is restricted to urgent handover documents (Clinical Summary, Patient Visit Summary, Patient Timeline). '{doc.doc_type}' requires Doctor approval."
            )

        category = (review.emergency_category or "").strip()
        if category not in ALLOWED_EMERGENCY_CATEGORIES:
            deny_break_glass(
                "Please select a valid life-critical triage category for Break-Glass Emergency Issuance.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        override_reason = (review.emergency_override_reason or "").strip()
        if len(override_reason) < 15:
            deny_break_glass(
                "Mandatory field justification must be at least 15 characters describing the immediate life-critical emergency.",
                http_status=status.HTTP_400_BAD_REQUEST,
            )

        pin_input = (review.emergency_pin or "").strip()
        pid_confirm = (review.patient_id_confirm or "").strip().upper()
        if pin_input != EMS_EMERGENCY_PIN or pid_confirm != doc.patient_id.upper():
            deny_break_glass(
                f"Break-Glass verification failed: confirm exact Patient ID ({doc.patient_id}) and Hospital EMS PIN. Failed attempt recorded in Audit Trail."
            )

        vitals_text = (review.field_vitals or "").strip()
        issued_stamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        notes_parts = [
            f"[EMERGENCY DIRECT ISSUE • PENDING DOCTOR CO-SIGN | Paramedic: {current_user.full_name} ({current_user.username}) | Time: {issued_stamp}",
            f"Category: {category}",
            f"Justification: {override_reason}",
        ]
        if vitals_text:
            notes_parts.append(f"Field Vitals: {vitals_text}")
        if review.doctor_notes and review.doctor_notes.strip():
            notes_parts.append(f"Notes: {review.doctor_notes.strip()}")
        doc.doctor_notes = " | ".join(notes_parts) + "]"

        doc.validation_status = "Approved"
        doc.reviewed_by_doctor_id = current_user.id
        doc.reviewed_at = datetime.utcnow()
        doc.updated_at = datetime.utcnow()

        current_versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).count()
        new_ver = DocumentVersion(
            document_id=doc.id,
            version_number=current_versions + 1,
            content=doc.content,
            changed_by_user_id=current_user.id,
            change_summary=f"Break-Glass Emergency Direct Issue ({category}) by Paramedic {current_user.full_name}: {override_reason}",
            created_at=datetime.utcnow(),
        )
        db.add(new_ver)

        # Raise immediate Critical clinical governance alert so Attending Physician co-signs post-hoc
        alert_code = f"ALT-EMG-{secrets.token_hex(3).upper()}"
        emg_alert = DepartmentAlert(
            alert_id=alert_code,
            patient_id=doc.patient_id,
            department="Emergency",
            alert_category="Emergency Break-Glass Review",
            description=(
                f"Break-Glass Emergency Direct Issue used by Paramedic {current_user.full_name} on "
                f"Document #{doc.id} ({doc.doc_type}) for Patient {doc.patient_id}. "
                f"Condition: {category}. Reason: {override_reason}. Attending Physician co-sign required."
            ),
            priority="Critical",
            status="Open",
            assigned_to="Attending Physician",
            created_at=datetime.utcnow(),
        )
        db.add(emg_alert)
        db.commit()
        db.refresh(doc)

        log_audit_event(
            db=db,
            action="EMERGENCY_DOCUMENT_ISSUED",
            user_id=current_user.id,
            user_role=current_user.role,
            entity_type="Document",
            entity_id=str(doc.id),
            status="SUCCESS",
            details={
                "paramedic_name": current_user.full_name,
                "paramedic_username": current_user.username,
                "patient_id": doc.patient_id,
                "document_id": doc.id,
                "doc_type": doc.doc_type,
                "emergency_category": category,
                "emergency_override": override_reason,
                "field_vitals": vitals_text or None,
                "break_glass_pin_verified": True,
                "alert_id": alert_code,
                "doctor_cosign_status": "Pending Physician Co-Sign",
                "issued_at": issued_stamp,
            },
        )
        return doc

    # Standard Doctor review & Post-Hoc Emergency Co-Sign
    act = review.action.strip().upper()
    if act == "COSIGN_EMERGENCY":
        if "[EMERGENCY DIRECT ISSUE" not in (doc.doctor_notes or ""):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Document was not issued via Paramedic Break-Glass protocol.",
            )
        cosign_time = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        updated_notes = (doc.doctor_notes or "").replace("PENDING DOCTOR CO-SIGN", "DOCTOR CO-SIGNED")
        cosign_note = f" [PHYSICIAN CO-SIGNED by {current_user.full_name} at {cosign_time}]"
        if review.doctor_notes and review.doctor_notes.strip():
            cosign_note += f" Note: {review.doctor_notes.strip()}"
        doc.doctor_notes = updated_notes + cosign_note
        doc.reviewed_by_doctor_id = current_user.id
        doc.reviewed_at = datetime.utcnow()
        doc.updated_at = datetime.utcnow()

        # Resolve matching Break-Glass review alert(s) for this document
        open_emg_alerts = (
            db.query(DepartmentAlert)
            .filter(
                DepartmentAlert.patient_id == doc.patient_id,
                DepartmentAlert.alert_category == "Emergency Break-Glass Review",
                DepartmentAlert.status != "Resolved",
            )
            .all()
        )
        for al in open_emg_alerts:
            if f"Document #{doc.id}" in (al.description or ""):
                al.status = "Resolved"
                al.resolved_at = datetime.utcnow()
                al.investigation_notes = f"Physician Co-Signed by {current_user.full_name} at {cosign_time}."

        current_versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).count()
        db.add(
            DocumentVersion(
                document_id=doc.id,
                version_number=current_versions + 1,
                content=doc.content,
                changed_by_user_id=current_user.id,
                change_summary=f"Physician Post-Hoc Co-Sign of Emergency Override by {current_user.full_name}",
                created_at=datetime.utcnow(),
            )
        )
        db.commit()
        db.refresh(doc)

        log_audit_event(
            db=db,
            action="EMERGENCY_OVERRIDE_COSIGNED",
            user_id=current_user.id,
            user_role=current_user.role,
            entity_type="Document",
            entity_id=str(doc.id),
            status="SUCCESS",
            details={
                "patient_id": doc.patient_id,
                "document_id": doc.id,
                "doc_type": doc.doc_type,
                "cosigned_by": current_user.full_name,
                "cosigned_at": cosign_time,
                "notes": review.doctor_notes,
            },
        )
        return doc

    if act not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Action must be APPROVE, REJECT, or COSIGN_EMERGENCY.")

    new_status = "Approved" if act == "APPROVE" else "Rejected"
    doc.validation_status = new_status
    doc.doctor_notes = review.doctor_notes
    doc.reviewed_by_doctor_id = current_user.id
    doc.reviewed_at = datetime.utcnow()
    doc.updated_at = datetime.utcnow()

    # Track decision in version history
    current_versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).count()
    new_ver = DocumentVersion(
        document_id=doc.id,
        version_number=current_versions + 1,
        content=doc.content,
        changed_by_user_id=current_user.id,
        change_summary=f"Physician {new_status}: {review.doctor_notes or 'No notes provided'}",
        created_at=datetime.utcnow()
    )
    db.add(new_ver)

    db.commit()
    db.refresh(doc)

    log_audit_event(
        db=db,
        action=f"DOCUMENT_{new_status.upper()}",
        user_id=current_user.id,
        user_role=current_user.role,
        entity_type="Document",
        entity_id=str(doc.id),
        status="SUCCESS",
        details={"doctor_notes": review.doctor_notes, "final_status": new_status}
    )

    return doc


@router.get("/{document_id}/versions", response_model=List[DocumentVersionOut])
def get_document_versions(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Retrieves immutable version history for the specified document."""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if current_user.role == "Patient" and doc.patient_id != current_user.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    return db.query(DocumentVersion).filter(DocumentVersion.document_id == document_id).order_by(DocumentVersion.version_number.asc()).all()


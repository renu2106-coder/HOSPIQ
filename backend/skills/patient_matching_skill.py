"""Patient Matching Skill as specified on Page 10 and Page 11 of the project document.

Implements multi-factor fuzzy identity resolution across disparate department sources:
- Name similarity (handles abbreviations/initials & OCR variants: 'R. Kumar', 'Ravi K.', 'RAVI KUMAR',
  and 'MD MEHARUNNISA BEGUM' vs 'MD MEHARUNNIHABUGUM')
- Normalized Date of Birth (handles '12/03/1998', '1998-03-12', '12-03-1998', '12-Mar-1998')
- Gender normalization ('M', 'Male', 'male', '1')
- UHID / External Hospital ID & Phone number matching
"""

import difflib
import re
from typing import Dict, Any, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
from backend.models.models import Patient, RegistrationRecord
from backend.skills.data_normalization_skill import normalize_date, normalize_gender, normalize_phone


def _strip_honorifics(name: str) -> str:
    cleaned = re.sub(r'(?i)\b(mr|mrs|ms|miss|dr|shri|smt|master)\.?\s+', '', name or "")
    return re.sub(r'\s+', ' ', cleaned).strip()


def compute_name_similarity(name1: str, name2: str) -> float:
    """Computes similarity between two names, handling initials ('R. Kumar', 'Ravi K.'), honorifics, and OCR variants."""
    n1 = _strip_honorifics(name1).lower()
    n2 = _strip_honorifics(name2).lower()

    if not n1 or not n2:
        return 0.0
    if n1 == n2:
        return 1.0

    tokens1 = [re.sub(r'[^a-z0-9]', '', t) for t in n1.split() if re.sub(r'[^a-z0-9]', '', t)]
    tokens2 = [re.sub(r'[^a-z0-9]', '', t) for t in n2.split() if re.sub(r'[^a-z0-9]', '', t)]

    best_score = difflib.SequenceMatcher(None, n1, n2).ratio()

    # Concatenated comparison helps when OCR/transliteration merges words ('meharunnisa begum' vs 'meharunnihabugum')
    merged1 = "".join(tokens1)
    merged2 = "".join(tokens2)
    if merged1 and merged2:
        merged_ratio = difflib.SequenceMatcher(None, merged1, merged2).ratio()
        if merged_ratio > best_score:
            best_score = merged_ratio

    # Handle abbreviated first name ('R. Kumar' vs 'Ravi Kumar') AND abbreviated last name ('Ravi K.' vs 'Ravi Kumar')
    if len(tokens1) >= 2 and len(tokens2) >= 2:
        first1, last1 = tokens1[0], tokens1[-1]
        first2, last2 = tokens2[0], tokens2[-1]

        # Pattern A: same surname & matching first initial ('r kumar' vs 'ravi kumar')
        if (last1 == last2 or difflib.SequenceMatcher(None, last1, last2).ratio() >= 0.85) and first1[0] == first2[0]:
            if len(first1) == 1 or len(first2) == 1 or first1 == first2:
                best_score = max(best_score, 0.92)

        # Pattern B: same first name & matching surname initial ('ravi k' vs 'ravi kumar')
        if (first1 == first2 or difflib.SequenceMatcher(None, first1, first2).ratio() >= 0.88) and last1[0] == last2[0]:
            if len(last1) == 1 or len(last2) == 1:
                best_score = max(best_score, 0.90)

        # Pattern C: shared prefix tokens (e.g., 'md meharunnisa' vs 'md meharunnihabugum')
        if tokens1[0] == tokens2[0] and len(merged1) >= 8 and len(merged2) >= 8:
            pfx_sim = difflib.SequenceMatcher(None, merged1[:12], merged2[:12]).ratio()
            if pfx_sim >= 0.82:
                best_score = max(best_score, merged_ratio)

    return round(min(1.0, best_score), 4)


def match_patient_identity(
    db: Session,
    candidate_name: Optional[str] = None,
    dob: Optional[str] = None,
    gender: Optional[str] = None,
    phone: Optional[str] = None,
    patient_id: Optional[str] = None,
    external_ids: Optional[list] = None,
) -> Dict[str, Any]:
    """Matches a candidate demographic profile against authoritative patient records in SQLite."""
    # 1. Exact canonical Patient ID match
    if patient_id:
        clean_id = patient_id.strip().upper()
        pat = db.query(Patient).filter(Patient.id == clean_id).first()
        if pat:
            return {
                "matched": True,
                "patient_id": pat.id,
                "confidence": 1.0,
                "match_reason": "Exact Patient ID Match",
                "patient_name": pat.full_name
            }

    # 2. External ID (UHID / OP Reg / MRN) match
    ext_candidates = [str(e).strip().upper() for e in (external_ids or []) if e]
    if patient_id and not re.match(r'^P\d{3}$', patient_id.strip().upper()):
        ext_candidates.insert(0, patient_id.strip().upper())

    for ext in ext_candidates:
        if len(ext) >= 3:
            pat_ext = db.query(Patient).filter(Patient.address.ilike(f"%{ext}%")).first()
            if pat_ext:
                return {
                    "matched": True,
                    "patient_id": pat_ext.id,
                    "confidence": 0.98,
                    "match_reason": f"Hospital ID / UHID Match ({ext})",
                    "patient_name": pat_ext.full_name
                }
            reg_hit = db.query(RegistrationRecord).filter(
                or_(
                    RegistrationRecord.address.ilike(f"%{ext}%"),
                    RegistrationRecord.raw_data_json.ilike(f"%{ext}%")
                )
            ).first()
            if reg_hit:
                matched_p = db.query(Patient).filter(Patient.id == reg_hit.patient_id).first()
                if matched_p:
                    return {
                        "matched": True,
                        "patient_id": matched_p.id,
                        "confidence": 0.97,
                        "match_reason": f"Registration Reference Match ({ext})",
                        "patient_name": matched_p.full_name
                    }

    clean_cand_name = (candidate_name or "").strip()
    if not clean_cand_name or clean_cand_name.lower().startswith("unknown patient"):
        return {
            "matched": False,
            "patient_id": None,
            "confidence": 0.0,
            "match_reason": "Insufficient patient identifiers for fuzzy match",
            "patient_name": None
        }

    norm_dob = normalize_date(dob) if dob else None
    norm_gen = normalize_gender(gender) if gender else "Unknown"
    norm_ph = normalize_phone(phone) if phone else None

    all_patients = db.query(Patient).all()
    best_match: Optional[Patient] = None
    best_score = 0.0
    best_name_sim = 0.0
    match_factors = []

    for p in all_patients:
        weight_sum = 0.45
        raw_score = 0.0
        factors = []

        name_sim = compute_name_similarity(clean_cand_name, p.full_name)
        raw_score += name_sim * 0.45
        if name_sim >= 0.80:
            factors.append(f"Name similarity {round(name_sim * 100)}%")

        if norm_dob and p.dob:
            weight_sum += 0.35
            p_dob = normalize_date(p.dob)
            if norm_dob == p_dob:
                raw_score += 0.35
                factors.append("Normalized DOB Match (100%)")
            else:
                raw_score -= 0.25

        if norm_gen != "Unknown" and p.gender and p.gender != "Unknown":
            weight_sum += 0.10
            if norm_gen.lower() == p.gender.lower():
                raw_score += 0.10
                factors.append("Gender Match")
            else:
                raw_score -= 0.12

        if norm_ph and p.contact_phone:
            clean_cp = normalize_phone(p.contact_phone)
            if clean_cp:
                weight_sum += 0.10
                if norm_ph == clean_cp or norm_ph[-8:] == clean_cp[-8:]:
                    raw_score += 0.10
                    factors.append("Phone Match")

        normalized_score = max(0.0, min(1.0, raw_score / weight_sum)) if weight_sum > 0 else 0.0

        if normalized_score > best_score:
            best_score = normalized_score
            best_match = p
            best_name_sim = name_sim
            match_factors = factors

    # Require strong overall normalized confidence AND reasonable name similarity
    if best_match and best_score >= 0.78 and best_name_sim >= 0.72:
        return {
            "matched": True,
            "patient_id": best_match.id,
            "confidence": round(best_score, 2),
            "match_reason": " + ".join(match_factors) or f"Fuzzy Identity Match ({round(best_name_sim * 100)}%)",
            "patient_name": best_match.full_name,
            "canonical_demographics": {
                "dob": best_match.dob,
                "gender": best_match.gender,
                "blood_group": best_match.blood_group
            }
        }

    return {
        "matched": False,
        "patient_id": None,
        "confidence": round(best_score, 2),
        "match_reason": "No patient record exceeded multi-factor confidence threshold (0.78)",
        "patient_name": None
    }

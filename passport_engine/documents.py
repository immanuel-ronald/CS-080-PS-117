"""Document checklist, expiry and police-verification scoring (BR-09 to BR-13)."""

from datetime import date

from . import config as C
from .calendar_utils import age_on
from .models import ValidationResult

ADDRESS_PROOFS = {
    "AADHAAR", "ELECTION_ID", "RATION_CARD", "UTILITY_BILL",
    "BANK_PASSBOOK", "RENT_AGREEMENT", "GAS_CONNECTION",
    "EMPLOYER_LETTER",
}

DOB_PROOFS = {
    "BIRTH_CERTIFICATE", "SCHOOL_LEAVING_CERT", "PAN_CARD",
    "MATRICULATION_CERT", "INSURANCE_POLICY",
}

PHOTO_TYPES = {"PHOTO"}
PARENT_TYPES = {"PARENT_PASSPORT", "ANNEXURE_D"}

RECOGNISED_TYPES = (
    ADDRESS_PROOFS | DOB_PROOFS | PHOTO_TYPES | PARENT_TYPES
    | {"OLD_PASSPORT", "PASSPORT"}
)


def _valid_documents(app, on_date):
    """Return recognised documents that are valid on the checked date."""
    best = {}

    for doc in app.documents:
        doc_type = doc.doc_type.strip().upper()
        status = doc.status.strip().upper()

        if doc_type not in RECOGNISED_TYPES:
            continue

        if status not in {"V", "S"}:
            continue

        if (
            doc.validity_date is not None
            and doc.validity_date < on_date
            and not (
                app.service == "RE-ISSUE"
                and doc_type == "OLD_PASSPORT"
            )
        ):
            continue

        points = 2 if status == "V" else 1
        best[doc_type] = max(best.get(doc_type, 0), points)

    return best


def validate_documents(app, on_date: date) -> ValidationResult:
    """Validate mandatory checklists and determine police verification mode."""

    valid = _valid_documents(app, on_date)

    gaps = []

    if app.service in {"NORMAL", "TATKAL"}:
        if not ADDRESS_PROOFS.intersection(valid):
            gaps.append("ADDRESS_PROOF")

        if not DOB_PROOFS.intersection(valid):
            gaps.append("DOB_PROOF")

        if not PHOTO_TYPES.intersection(valid):
            gaps.append("PHOTO")

    elif app.service == "RE-ISSUE":
        if "OLD_PASSPORT" not in valid:
            gaps.append("OLD_PASSPORT")

        if app.address_changed and not ADDRESS_PROOFS.intersection(valid):
            gaps.append("ADDRESS_PROOF")

    elif app.service == "PCC":
        if "PASSPORT" not in valid:
            gaps.append("PASSPORT")

        if not ADDRESS_PROOFS.intersection(valid):
            gaps.append("ADDRESS_PROOF")

    else:
        gaps.append("UNKNOWN_SERVICE")

    if age_on(app.dob, on_date) < 18:
        if not PARENT_TYPES.intersection(valid):
            gaps.append("PARENT_PASSPORT_OR_ANNEXURE_D")

    if gaps:
        return ValidationResult(
            status="DOC_BLOCK",
            score=0,
            mode="DOC_BLOCK",
            gaps=gaps,
        )

    if app.service == "RE-ISSUE" and not app.address_changed:
        return ValidationResult(
            status="VALID",
            score=0,
            mode="SKIP",
            gaps=[],
        )

    if C.SCORE_MODE == "BEST_PER_GROUP":
        groups = [
            ADDRESS_PROOFS, DOB_PROOFS, PHOTO_TYPES,
            PARENT_TYPES, {"OLD_PASSPORT"}, {"PASSPORT"},
        ]
        score = sum(
            max((valid.get(t, 0) for t in group), default=0)
            for group in groups
        )
    else:
        score = sum(valid.values())

    if score >= 6:
        mode = "POST"
    elif score >= 3:
        mode = "PRE"
    else:
        mode = "DOC_BLOCK"

    return ValidationResult(
        status="VALID" if mode != "DOC_BLOCK" else "DOC_BLOCK",
        score=score,
        mode=mode,
        gaps=[] if mode != "DOC_BLOCK" else ["INSUFFICIENT_DOCUMENT_SCORE"],
    )
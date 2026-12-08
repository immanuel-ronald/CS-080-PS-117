from datetime import date

from passport_engine.documents import validate_documents
from passport_engine.models import Application, Document


CHECK_DATE = date(2026, 12, 10)


def make_app(service="NORMAL", dob=date(1995, 5, 10),
             documents=None, address_changed=False):
    return Application(
        app_id="TEST01",
        dob=dob,
        service=service,
        booklet_pages=36,
        centre_id="C01",
        applied_at=date(2026, 12, 7).__class__(2026, 12, 7),
        documents=documents or [],
        address_changed=address_changed,
    )


def test_normal_missing_documents_is_blocked():
    app = make_app()
    result = validate_documents(app, CHECK_DATE)
    assert result.status == "DOC_BLOCK"
    assert "ADDRESS_PROOF" in result.gaps
    assert "DOB_PROOF" in result.gaps
    assert "PHOTO" in result.gaps


def test_expiring_on_appointment_date_is_valid():
    docs = [
        Document("AADHAAR", "V", CHECK_DATE),
        Document("PAN_CARD", "V", CHECK_DATE),
        Document("PHOTO", "V", CHECK_DATE),
    ]
    result = validate_documents(make_app(documents=docs), CHECK_DATE)
    assert result.status == "VALID"


def test_expired_address_proof_is_not_accepted():
    docs = [
        Document("AADHAAR", "V", date(2026, 12, 9)),
        Document("PAN_CARD", "V"),
        Document("PHOTO", "V"),
    ]
    result = validate_documents(make_app(documents=docs), CHECK_DATE)
    assert result.status == "DOC_BLOCK"
    assert "ADDRESS_PROOF" in result.gaps


def test_minor_needs_parent_passport_or_annexure_d():
    docs = [
        Document("AADHAAR", "V"),
        Document("PAN_CARD", "V"),
        Document("PHOTO", "V"),
    ]
    app = make_app(dob=date(2012, 1, 1), documents=docs)
    result = validate_documents(app, CHECK_DATE)
    assert result.status == "DOC_BLOCK"
    assert "PARENT_PASSPORT_OR_ANNEXURE_D" in result.gaps


def test_minor_with_annexure_d_is_accepted():
    docs = [
        Document("AADHAAR", "V"),
        Document("PAN_CARD", "V"),
        Document("PHOTO", "V"),
        Document("ANNEXURE_D", "V"),
    ]
    app = make_app(dob=date(2012, 1, 1), documents=docs)
    result = validate_documents(app, CHECK_DATE)
    assert result.status == "VALID"


def test_reissue_old_passport_can_be_expired():
    docs = [Document("OLD_PASSPORT", "V", date(2020, 1, 1))]
    app = make_app(
        service="RE-ISSUE",
        documents=docs,
        address_changed=False,
    )
    result = validate_documents(app, CHECK_DATE)
    assert result.status == "VALID"
    assert result.mode == "SKIP"


def test_reissue_requires_old_passport_with_valid_status():
    docs = [Document("OLD_PASSPORT", "N", date(2020, 1, 1))]
    app = make_app(service="RE-ISSUE", documents=docs)
    result = validate_documents(app, CHECK_DATE)
    assert result.status == "DOC_BLOCK"
    assert "OLD_PASSPORT" in result.gaps


def test_police_verification_score():
    docs = [
        Document("AADHAAR", "V"),
        Document("PAN_CARD", "V"),
        Document("PHOTO", "V"),
    ]
    result = validate_documents(make_app(documents=docs), CHECK_DATE)
    assert result.score == 6
    assert result.mode == "POST"

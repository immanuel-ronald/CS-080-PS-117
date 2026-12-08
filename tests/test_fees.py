from datetime import date, datetime

from passport_engine.fees import compute_fee, calculate_refund
from passport_engine.models import Application


def make_app(**overrides):
    data = {
        "app_id": "A1",
        "dob": date(1995, 5, 10),
        "service": "NORMAL",
        "booklet_pages": 36,
        "centre_id": "C01",
        "applied_at": datetime(2026, 12, 7, 10, 0),
    }
    data.update(overrides)
    return Application(**data)


def test_normal_36_page_fee():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    assert fee.total == 1500


def test_normal_60_page_fee():
    fee = compute_fee(make_app(booklet_pages=60), date(2026, 12, 20))
    assert fee.total == 2000


def test_tatkal_surcharge():
    fee = compute_fee(make_app(service="TATKAL"), date(2026, 12, 20))
    assert fee.tatkal == 2000
    assert fee.total == 3500


def test_minor_fee():
    fee = compute_fee(make_app(dob=date(2015, 5, 10)), date(2026, 12, 20))
    assert fee.total == 1000


def test_senior_discount():
    fee = compute_fee(make_app(dob=date(1960, 5, 10)), date(2026, 12, 20))
    assert fee.discount == 150
    assert fee.total == 1350


def test_pcc_fee():
    fee = compute_fee(make_app(service="PCC"), date(2026, 12, 20))
    assert fee.total == 500


def test_lost_damaged_reissue_penalty():
    fee = compute_fee(
        make_app(service="RE-ISSUE", lost_damaged=True),
        date(2026, 12, 20),
    )
    assert fee.penalty == 1500
    assert fee.total == 3000


def test_refund_more_than_48_hours():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 17, 9, 0),
    )
    assert refund == 1400


def test_refund_between_24_and_48_hours():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 18, 22,0),
    )
    assert refund == 750


def test_refund_under_24_hours():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 19, 12, 0),
    )
    assert refund == 0

def test_refund_exactly_48_hours():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 18, 10, 0),
    )
    assert refund == 750


def test_refund_exactly_24_hours():
    fee = compute_fee(make_app(), date(2026, 12, 20))
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 19, 10, 0),
    )
    assert refund == 750


def test_tatkal_surcharge_is_not_refunded():
    fee = compute_fee(
        make_app(service="TATKAL"),
        date(2026, 12, 20),
    )
    refund = calculate_refund(
        fee,
        datetime(2026, 12, 20, 10, 0),
        datetime(2026, 12, 17, 9, 0),
    )
    assert refund == 1400


def test_reissue_after_three_years():
    fee = compute_fee(
        make_app(
            service="RE-ISSUE",
            passport_expiry=date(2020, 1, 1),
        ),
        date(2026, 12, 20),
    )
    assert fee.penalty == 1500
    assert fee.total == 3000


def test_lost_damaged_60_page_reissue():
    fee = compute_fee(
        make_app(
            service="RE-ISSUE",
            booklet_pages=60,
            lost_damaged=True,
        ),
        date(2026, 12, 20),
    )
    assert fee.penalty == 1500
    assert fee.total == 3500


def test_senior_tatkal_discount():
    fee = compute_fee(
        make_app(
            service="TATKAL",
            dob=date(1960, 5, 10),
        ),
        date(2026, 12, 20),
    )
    assert fee.discount == 150
    assert fee.tatkal == 2000
    assert fee.total == 3350
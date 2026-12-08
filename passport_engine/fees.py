"""Fee calculation and cancellation refunds (BR-21 to BR-26, BR-33, BR-34)."""

from datetime import datetime

from .calendar_utils import age_on, add_years
from .models import Fee


NORMAL_FEES = {
    36: 1500,
    60: 2000,
}

TATKAL_SURCHARGE = 2000
MINOR_FEE = 1000
PCC_FEE = 500


def compute_fee(app, appointment_date):
    """Calculate the fee once, using age and service on appointment date."""

    age = age_on(app.dob, appointment_date)
    pages = app.booklet_pages

    if pages not in NORMAL_FEES:
        raise ValueError(f"Unsupported booklet size: {pages}")

    base = NORMAL_FEES[pages]
    penalty = 0
    tatkal = 0

    if app.service == "PCC":
        base = PCC_FEE

    elif app.service == "RE-ISSUE":
        if app.lost_damaged:
            total_reissue = 3000 if pages == 36 else 3500
            penalty = total_reissue - base

        elif (
            app.passport_expiry is not None
            and appointment_date > add_years(app.passport_expiry, 3)
        ):
            total_reissue = 3000
            penalty = total_reissue - base

    elif age < 15:
        base = MINOR_FEE
        if pages == 60:
            app.booklet_pages = 36

    if app.service == "TATKAL":
        tatkal = TATKAL_SURCHARGE

    discount = 0
    if age >= 60:
        discount = round(base * 0.10)

    total = base - discount + penalty + tatkal

    return Fee(
        base=base,
        discount=discount,
        penalty=penalty,
        tatkal=tatkal,
        total=total,
    )


def calculate_refund(fee, appointment_start, cancellation_time):
    """Calculate cancellation refund based on time remaining before appointment."""

    if not isinstance(appointment_start, datetime):
        raise TypeError("appointment_start must be a datetime")

    if not isinstance(cancellation_time, datetime):
        raise TypeError("cancellation_time must be a datetime")

    refundable_amount = fee.total - fee.tatkal
    hours_remaining = (
        appointment_start - cancellation_time
    ).total_seconds() / 3600

    if hours_remaining > 48:
        return max(0, refundable_amount - 100)

    if hours_remaining >= 24:
        return refundable_amount // 2

    return 0

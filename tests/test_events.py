from datetime import date, datetime, timedelta

from passport_engine.engine import Engine
from passport_engine.events import process_event, process_events
from passport_engine.models import Application, Document, Event
from passport_engine.slots import DayPlan


START_DAY = date(2026, 11, 3)
APPLIED_AT = datetime(2026, 11, 1, 8, 0)
ALLOCATE_AT = datetime(2026, 11, 2, 8, 0)


def make_engine(slot_cap=3, day_cap=None, days=60):
    calendar = {}
    for offset in range(days):
        day = START_DAY + timedelta(days=offset)
        plan = DayPlan("C01", day, slot_cap=slot_cap, day_cap=day_cap)
        calendar[("C01", day)] = plan
    return Engine(calendar)


def make_app(app_id="A1", **overrides):
    values = {
        "app_id": app_id,
        "dob": date(1990, 5, 10),
        "service": "RE-ISSUE",
        "booklet_pages": 36,
        "centre_id": "C01",
        "applied_at": APPLIED_AT,
        "documents": [Document("OLD_PASSPORT", "V")],
    }
    values.update(overrides)
    return Application(**values)


def book(engine, app):
    engine.add_application(app)
    engine.allocate_batch(ALLOCATE_AT)
    assert app.status == "BOOKED"


def emit(engine, when, event_type, app_id="A1", arg1=None, arg2=None):
    return process_event(engine, Event(when, event_type, app_id, arg1, arg2))


def test_reschedule_at_exactly_24_hours_is_free_and_later_request_is_rejected():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    old_fee = app.fee
    first = app.booking

    result = emit(engine, first.start_dt - timedelta(hours=24), "RESCHEDULE", arg1="2026-11-12")
    assert "-> OK" in result[0]
    assert app.reschedule_count == 1
    assert app.booking.day == date(2026, 11, 12)
    assert app.fee is old_fee

    current = app.booking
    result = emit(engine, current.start_dt - timedelta(hours=23), "RESCHEDULE", arg1="2026-11-13")
    assert "RESCHEDULE_TOO_LATE" in result[0]
    assert app.booking is current
    assert app.reschedule_count == 1


def test_failed_reschedule_restores_the_original_booking():
    engine = make_engine(days=1)
    app = make_app()
    book(engine, app)
    booking = app.booking

    result = emit(engine, datetime(2026, 11, 2, 8), "RESCHEDULE", arg1="2026-11-10")

    assert "NO_PUBLISHED_SLOTS_IN_WINDOW" in result[0]
    assert app.booking is booking
    assert app.status == "BOOKED"
    assert app.reschedule_count == 0
    assert app.app_id in engine.cal[("C01", booking.day)].slots[booking.slot_idx].booked


def test_cancellation_releases_booking_and_applies_refund():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    emit(engine, datetime(2026, 11, 2, 8), "RESCHEDULE", arg1="2026-11-10")
    booking = app.booking

    result = emit(engine, booking.start_dt - timedelta(hours=48), "CANCEL")
    assert "refund=750" in result[0]
    assert app.status == "CANCELLED"
    assert app.booking is None
    assert app.app_id not in engine.cal[("C01", booking.day)].slots[booking.slot_idx].booked


def test_third_reschedule_requires_seven_elapsed_days_and_fourth_is_refused():
    engine = make_engine()
    app = make_app()
    book(engine, app)

    emit(engine, datetime(2026, 11, 2, 8), "RESCHEDULE", arg1="2026-11-10")
    emit(engine, datetime(2026, 11, 3, 8), "RESCHEDULE", arg1="2026-11-12")
    early = emit(engine, datetime(2026, 11, 7, 8), "RESCHEDULE", arg1="2026-11-13")
    assert "THIRD_RESCHEDULE_TOO_EARLY" in early[0]
    assert app.reschedule_count == 2

    third = emit(engine, datetime(2026, 11, 8, 8), "RESCHEDULE", arg1="2026-11-14")
    assert "-> OK" in third[0]
    assert app.reschedule_count == 3
    assert app.queue_time == datetime(2026, 11, 8, 8)

    fourth = emit(engine, datetime(2026, 11, 9, 8), "RESCHEDULE", arg1="2026-11-16")
    assert "RESCHEDULE_LIMIT" in fourth[0]
    assert app.reschedule_count == 3


def test_no_show_expires_appointment_and_allows_free_rebooking_within_30_days():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    old_fee = app.fee

    missed = app.booking.start_dt + timedelta(minutes=5)
    result = emit(engine, missed, "NOSHOW")
    assert "EXPIRED" in result[0]
    assert app.status == "EXPIRED"
    assert app.booking.status == "EXPIRED"
    assert app.no_show_count == 1

    result = emit(engine, missed + timedelta(days=1), "REBOOK")
    assert "-> OK" in result[0]
    assert app.status == "BOOKED"
    assert app.rebook_count == 1
    assert app.fee is old_fee


def test_no_show_before_appointment_does_not_change_booking():
    engine = make_engine()
    app = make_app()
    book(engine, app)

    result = emit(engine, app.booking.start_dt - timedelta(seconds=1), "NOSHOW")

    assert "NOSHOW_BEFORE_APPOINTMENT" in result[0]
    assert app.status == "BOOKED"
    assert app.no_show_count == 0


def test_rebooking_after_30_days_is_rejected():
    engine = make_engine(days=90)
    app = make_app()
    book(engine, app)
    missed = app.booking.start_dt + timedelta(minutes=5)
    emit(engine, missed, "NOSHOW")

    result = emit(engine, missed + timedelta(days=30, seconds=1), "REBOOK")
    assert "REBOOK_WINDOW_EXPIRED" in result[0]
    assert app.status == "EXPIRED"
    assert app.rebook_count == 0


def test_second_no_show_forfeits_application_and_blocks_another_rebooking():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    fee = app.fee
    first_miss = app.booking.start_dt + timedelta(minutes=5)
    emit(engine, first_miss, "NOSHOW")
    emit(engine, first_miss + timedelta(days=1), "REBOOK")
    second_miss = app.booking.start_dt + timedelta(minutes=5)

    result = emit(engine, second_miss, "NOSHOW")
    assert "FORFEITED" in result[0]
    assert app.status == "FORFEITED"
    assert app.no_show_count == 2
    assert app.fee is fee
    assert "REBOOK_NOT_ALLOWED" in emit(engine, second_miss + timedelta(days=1), "REBOOK")[0]


def test_events_at_equal_timestamps_follow_explicit_order():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    when = app.booking.start_dt + timedelta(minutes=5)

    output = process_events(engine, [
        Event(when, "REBOOK", app.app_id, order=2),
        Event(when, "NOSHOW", app.app_id, order=1),
    ])

    assert "EXPIRED" in output[0]
    assert "-> OK" in output[1]
    assert app.status == "BOOKED"


def _noshows(engine, count, slot_cap=1):
    apps = []
    for index in range(count):
        app = make_app(f"N{index}")
        engine.add_application(app)
        apps.append(app)
    engine.allocate_batch(ALLOCATE_AT)
    for app in apps:
        emit(engine, app.booking.start_dt + timedelta(minutes=5), "NOSHOW", app.app_id)
    return apps


def _walkin(engine, app_id, when, **overrides):
    values = {"dob": date(1950, 1, 1), "channel": "WALKIN"}
    values.update(overrides)
    app = make_app(app_id, **values)
    engine.add_application(app)
    result = emit(engine, when, "WALKIN", app_id, "c01", when.date().isoformat())
    return app, result


def test_walkin_requires_senior_or_differently_abled_eligibility():
    engine = make_engine(slot_cap=2)
    _noshows(engine, 1)
    ineligible = make_app("W", channel="WALKIN")
    engine.add_application(ineligible)

    result = emit(engine, datetime(2026, 11, 3, 9, 8), "WALKIN", "W", "C01", "2026-11-03")
    assert "WALKIN_NOT_ELIGIBLE" in result[0]
    assert ineligible.status == "WALKIN_PENDING"

    eligible, result = _walkin(
        engine,
        "DA",
        datetime(2026, 11, 3, 9, 8),
        dob=date(1990, 1, 1),
        differently_abled=True,
    )
    assert "-> OK" in result[0]
    assert eligible.status == "BOOKED"


def test_walkin_uses_most_recent_vacated_slot_after_close():
    engine = make_engine(slot_cap=1)
    scheduled = [make_app("S0"), make_app("S1")]
    for app in scheduled:
        engine.add_application(app)
    engine.allocate_batch(ALLOCATE_AT)
    assert [app.booking.slot_idx for app in scheduled] == [0, 1]

    for app in scheduled:
        emit(engine, app.booking.start_dt + timedelta(minutes=5), "NOSHOW", app.app_id)
    app, result = _walkin(engine, "W", datetime(2026, 11, 3, 15, 50))

    assert "after scheduled applicants" in result[0]
    assert app.booking.slot_idx == 1


def test_scheduled_applicant_remains_ahead_of_walkin_in_the_same_slot():
    engine = make_engine(slot_cap=2)
    scheduled = [make_app("S0"), make_app("S1")]
    for app in scheduled:
        engine.add_application(app)
    engine.allocate_batch(ALLOCATE_AT)
    assert scheduled[0].booking.slot_idx == scheduled[1].booking.slot_idx == 0

    emit(engine, scheduled[0].booking.start_dt + timedelta(minutes=5), "NOSHOW", "S0")
    app, result = _walkin(engine, "W", datetime(2026, 11, 3, 9, 8))
    slot = engine.cal[("C01", date(2026, 11, 3))].slots[0]

    assert "after scheduled applicants" in result[0]
    assert scheduled[1].app_id in slot.booked
    assert app.app_id in slot.walkins
    assert app.booking.slot_idx == 0


def test_walkin_no_show_vacates_the_slot_again():
    engine = make_engine(slot_cap=1)
    _noshows(engine, 1)
    first, first_result = _walkin(engine, "W1", datetime(2026, 11, 3, 9, 8))
    assert "-> OK" in first_result[0]

    emit(engine, datetime(2026, 11, 3, 9, 10), "NOSHOW", first.app_id)
    second, second_result = _walkin(engine, "W2", datetime(2026, 11, 3, 9, 12))

    assert "-> OK" in second_result[0]
    assert second.booking.slot_idx == 0


def test_walkin_daily_capacity_is_floor_of_ten_percent():
    engine = make_engine(day_cap=35)
    _noshows(engine, 4)
    results = []
    for index in range(4):
        _, result = _walkin(engine, f"W{index}", datetime(2026, 11, 3, 15, 50))
        results.append(result[0])

    plan = engine.cal[("C01", date(2026, 11, 3))]
    assert plan.walkin_count == 3
    assert sum("-> OK" in result for result in results) == 3
    assert "WALKIN_CAPACITY" in results[3]


def test_third_reschedule_gives_earlier_waiter_first_choice():
    day = date(2026, 11, 12)
    engine = Engine({("C01", day): DayPlan("C01", day, slot_cap=1)})
    app = make_app()
    book(engine, app)
    app.reschedule_count = 2
    waiting = make_app("Waiting")
    engine.add_application(waiting)
    waiting.status = "WAITLISTED"

    result = emit(engine, datetime(2026, 11, 8, 8), "RESCHEDULE")

    assert "-> OK" in result[0]
    assert waiting.booking.slot_idx == 1
    assert app.booking.slot_idx == 2


def test_free_rebooking_accepts_exactly_thirty_days():
    engine = make_engine()
    app = make_app()
    book(engine, app)
    missed = app.booking.start_dt
    fee = app.fee
    emit(engine, missed, "NOSHOW")
    result = emit(engine, missed + timedelta(days=30), "REBOOK")
    assert "-> OK" in result[0]
    assert app.fee is fee


def test_senior_tatkal_applicant_is_outside_walkin_categories():
    engine = make_engine()
    _noshows(engine, 1)
    app, result = _walkin(engine, "T", datetime(2026, 11, 3, 9, 8), service="TATKAL",
                          documents=[Document(t, "V") for t in ("AADHAAR", "BIRTH_CERTIFICATE", "PHOTO")])
    assert "WALKIN_NOT_ELIGIBLE" in result[0]
    assert app.booking is None

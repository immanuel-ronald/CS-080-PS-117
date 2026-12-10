"""Event processing for reschedules, cancellations, no-shows, rebooking and walk-ins."""

from datetime import timedelta
from typing import Iterable, List, Optional

from .calendar_utils import parse_date, parse_time
from .engine import Engine
from .fees import calculate_refund, compute_fee
from .models import Application, Booking, Event
from .priority import effective_category
from .slots import walkin_cap
from .documents import validate_documents


def _event_line(event: Event, result: str, detail: str = "") -> str:
    suffix = f" | {detail}" if detail else ""
    return f"[{event.event_time:%Y-%m-%d %H:%M}] {event.event_type} {event.app_id} -> {result}{suffix}"


def _reject(event: Event, reason: str) -> List[str]:
    return [_event_line(event, f"REFUSED {reason}")]


def _application(engine: Engine, event: Event) -> Optional[Application]:
    return engine.apps.get(event.app_id)


def _release_booking(engine: Engine, app: Application) -> Booking:
    booking = app.booking
    if booking is not None and booking.pool == "WALKIN":
        plan = engine.cal[(booking.centre_id, booking.day)]
        plan.slots[booking.slot_idx].walkins.remove(app.app_id)
        app.booking = None
        return booking
    return engine.release_booking(app)


def _restore_booking(engine: Engine, app: Application, booking: Booking) -> None:
    if booking.pool == "WALKIN":
        engine.cal[(booking.centre_id, booking.day)].slots[booking.slot_idx].walkins.append(app.app_id)
        app.booking = booking
        app.status = "BOOKED"
        return
    engine.restore_booking(app, booking)


def _reschedule(engine: Engine, event: Event, app: Application) -> List[str]:
    booking = app.booking
    if app.status != "BOOKED" or booking is None:
        return _reject(event, "NOT_BOOKED")
    if app.reschedule_count >= 3:
        return _reject(event, "RESCHEDULE_LIMIT")
    if event.event_time > booking.start_dt - timedelta(hours=24):
        return _reject(event, "RESCHEDULE_TOO_LATE")
    third_reschedule = app.reschedule_count == 2
    if third_reschedule and event.event_time < app.applied_at + timedelta(days=7):
        return _reject(event, "THIRD_RESCHEDULE_TOO_EARLY")

    try:
        pref_date = parse_date(event.arg1) if event.arg1 else None
        pref_time = parse_time(event.arg2) if event.arg2 else None
    except ValueError:
        return _reject(event, "INVALID_TARGET")

    old_queue_time = app.queue_time
    promotions = []
    if third_reschedule:
        app.queue_time = event.event_time
        # Keep the original seat reserved in case higher-priority applicants
        # take the last alternative and the reschedule must be refused.
        promotions = engine.drain_waitlist(event.event_time, ahead_of=engine._rank_key(app, event.event_time))
    old_booking = _release_booking(engine, app)
    candidate, reason = engine.find_slot(
        app,
        event.event_time,
        exclude=(old_booking.centre_id, old_booking.day, old_booking.slot_idx),
        pref_date=pref_date,
        pref_time=pref_time,
        anchor=event.event_time.date(),
    )
    if candidate is None:
        _restore_booking(engine, app, old_booking)
        app.queue_time = old_queue_time
        return _reject(event, reason or "NO_CAPACITY_IN_WINDOW") + promotions

    app.reschedule_count += 1
    new_booking = engine.commit(app, candidate, "rescheduled; no fee charged or refunded")
    lines = [_event_line(
        event,
        "OK",
        f"{new_booking.centre_id} {new_booking.day} {new_booking.start:%H:%M}",
    )]
    lines.extend(promotions)
    lines.extend(engine.drain_waitlist(event.event_time))
    return lines


def _cancel(engine: Engine, event: Event, app: Application) -> List[str]:
    if app.status != "BOOKED" or app.booking is None:
        return _reject(event, "NOT_BOOKED")
    booking = app.booking
    refund = calculate_refund(app.fee, booking.start_dt, event.event_time)
    _release_booking(engine, app)
    app.status = "CANCELLED"
    lines = [_event_line(event, "OK", f"refund={refund}")]
    lines.extend(engine.drain_waitlist(event.event_time))
    return lines


def _no_show(engine: Engine, event: Event, app: Application) -> List[str]:
    booking = app.booking
    if app.status != "BOOKED" or booking is None:
        return _reject(event, "NOT_BOOKED")
    if event.event_time < booking.start_dt:
        return _reject(event, "NOSHOW_BEFORE_APPOINTMENT")

    plan = engine.cal[(booking.centre_id, booking.day)]
    if booking.pool == "WALKIN":
        plan.slots[booking.slot_idx].walkins.remove(app.app_id)
    else:
        plan.vacate_noshow(app.app_id, booking.slot_idx, booking.pool)
    plan.slots[booking.slot_idx].noshows.append(app.app_id)
    booking.status = "EXPIRED"
    app.no_show_count += 1
    app.no_show_at = event.event_time
    if app.no_show_count >= 2:
        app.status = "FORFEITED"
        result = "FORFEITED"
    else:
        app.status = "EXPIRED"
        result = "EXPIRED"
    return [_event_line(event, "OK", result)]


def _rebook(engine: Engine, event: Event, app: Application) -> List[str]:
    if app.status != "EXPIRED" or app.no_show_count != 1 or app.no_show_at is None:
        return _reject(event, "REBOOK_NOT_ALLOWED")
    if app.rebook_count >= 1:
        return _reject(event, "REBOOK_LIMIT")
    if event.event_time < app.no_show_at or event.event_time > app.no_show_at + timedelta(days=30):
        return _reject(event, "REBOOK_WINDOW_EXPIRED")

    candidate, reason = engine.find_slot(
        app,
        event.event_time,
        anchor=event.event_time.date(),
    )
    if candidate is None:
        return _reject(event, reason or "NO_CAPACITY_IN_WINDOW")
    app.queue_time = event.event_time
    booking = engine.commit(app, candidate, "free rebooking after no-show")
    app.rebook_count += 1
    lines = [_event_line(
        event,
        "OK",
        f"{booking.centre_id} {booking.day} {booking.start:%H:%M}; no fee charged",
    )]
    lines.extend(engine.drain_waitlist(event.event_time))
    return lines


def _walkin(engine: Engine, event: Event, app: Application) -> List[str]:
    if app.status != "WALKIN_PENDING":
        if app.status == "BOOKED":
            return _reject(event, "ACTIVE_APPOINTMENT_EXISTS")
        return _reject(event, "WALKIN_NOT_PENDING")
    if app.channel != "WALKIN":
        return _reject(event, "WALKIN_CHANNEL_REQUIRED")
    try:
        centre_id = (event.arg1 or "").strip()
        requested_day = parse_date(event.arg2) if event.arg2 else event.event_time.date()
    except ValueError:
        return _reject(event, "INVALID_TARGET")
    centre_id = next(
        (known for known in engine.centre_days if known.casefold() == centre_id.casefold()),
        "",
    )
    if not centre_id or requested_day != event.event_time.date():
        return _reject(event, "UNKNOWN_CENTRE_OR_DAY")

    plan = engine.cal.get((centre_id, requested_day))
    if plan is None:
        return _reject(event, "NO_PUBLISHED_SLOTS")
    category, detail = effective_category(app, requested_day)
    if category not in {"SENIOR_CITIZEN", "DIFFERENTLY_ABLED"}:
        return _reject(event, "WALKIN_NOT_ELIGIBLE")
    if plan.walkin_count >= walkin_cap(plan.day_cap):
        return _reject(event, "WALKIN_CAPACITY")
    slot_idx = plan.walkin_slot(event.event_time)
    if slot_idx is None:
        return _reject(event, "NO_VACATED_SLOT")
    if validate_documents(app, requested_day).status != "VALID":
        return _reject(event, "DOCUMENTS_NOT_VALID")

    slot = plan.slots[slot_idx]
    slot.walkins.append(app.app_id)
    plan.walkin_count += 1
    app.booking = Booking(
        centre_id,
        requested_day,
        slot_idx,
        slot.start,
        "WALKIN",
        "SCHEDULED",
        category,
        f"{detail}; served after scheduled applicants",
    )
    app.status = "BOOKED"
    app.validation = validate_documents(app, requested_day)
    if app.fee is None:
        app.fee = compute_fee(app, requested_day)
    return [_event_line(
        event,
        "OK",
        f"{centre_id} {requested_day} {slot.start:%H:%M}; after scheduled applicants",
    )]


def process_event(engine: Engine, event: Event) -> List[str]:
    """Apply one event after processing any quota releases due at its timestamp."""
    engine.advance_clock(event.event_time)
    app = _application(engine, event)
    if app is None:
        lines = _reject(event, "UNKNOWN_APPLICATION")
    else:
        event_type = event.event_type.strip().upper()
        if event_type == "RESCHEDULE":
            lines = _reschedule(engine, event, app)
        elif event_type == "CANCEL":
            lines = _cancel(engine, event, app)
        elif event_type == "NOSHOW":
            lines = _no_show(engine, event, app)
        elif event_type == "REBOOK":
            lines = _rebook(engine, event, app)
        elif event_type == "WALKIN":
            lines = _walkin(engine, event, app)
        else:
            lines = _reject(event, "UNKNOWN_EVENT")
    engine.log.extend(lines)
    return lines


def process_events(engine: Engine, events: Iterable[Event]) -> List[str]:
    """Process events chronologically, preserving input order for timestamp ties."""
    ordered = sorted(enumerate(events), key=lambda item: (item[1].event_time, item[1].order, item[0]))
    return [line for _, event in ordered for line in process_event(engine, event)]

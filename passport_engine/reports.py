"""Deterministic text reports for one allocation run."""
from collections import Counter

from .priority import priority_key


def line(*fields):
    return " | ".join(str(field) for field in fields)


def appointment(app):
    b = app.booking
    return f"{b.centre_id} {b.day} {b.start:%H:%M}" if b else ""


def allocation(app):
    b = app.booking
    if b:
        return line(app.app_id, "ALLOCATED", b.centre_id, b.day, b.start.strftime("%H:%M"), b.category, b.reason)
    return line(app.app_id, app.status, app.reject_reason or app.note)


def day_sheets(engine):
    rows, delay = [], 0
    for (centre, day), plan in sorted(engine.cal.items()):
        waiting = []
        for slot in plan.slots:
            scheduled = sorted(slot.booked, key=lambda aid: priority_key(engine.apps[aid], day))
            arrivals = waiting + scheduled + slot.walkins
            served, waiting = arrivals[:slot.cap], arrivals[slot.cap:]
            delay += len(waiting)
            rows.append(line(centre, day, slot.start.strftime("%H:%M"), "SERVED", ",".join(served),
                             "WAIT", ",".join(waiting), "NOSHOW", ",".join(slot.noshows)))
        if waiting:
            rows.append(line(centre, day, "AFTER CLOSE", "WAIT", ",".join(waiting)))
    return rows, delay


def finish(engine, validation, allocations, refunds, errors):
    fees, ledger, letters, final = [], [], [], []
    counts = Counter()
    for app in engine.apps.values():
        aid, fee = app.app_id, app.fee
        counts[app.status] += 1
        final.append(line(aid, app.status, appointment(app), app.reject_reason or app.note))
        if fee:
            fees.append(line(aid, f"base={fee.base}", f"discount={fee.discount}", f"penalty={fee.penalty}",
                             f"tatkal={fee.tatkal}", f"total={fee.total}"))
            ledger.append(line(aid, "CHARGE", fee.total))
        if aid in refunds:
            ledger.append(line(aid, "REFUND", refunds[aid]))
        if app.status == "BOOKED":
            letters.append(line(aid, app.name, appointment(app), app.service, app.booking.category,
                                f"verification={app.validation.mode}", f"paid={fee.total}"))
    sheets, delay = day_sheets(engine)
    reports = {"validation.txt": validation, "allocations.txt": allocations, "fees.txt": fees,
               "events.log": engine.log, "fee_ledger.txt": ledger, "final_status.txt": final,
               "day_sheets.txt": sheets, "appointment_letters.txt": letters, "input_errors.txt": errors,
               "summary.txt": [line("APPLICATIONS", sum(counts.values())), *[line(k, counts[k]) for k in sorted(counts)],
                               line("DELAY_SLOT_INTERVALS", delay)]}
    return {name: "".join(row + "\n" for row in rows) for name, rows in reports.items()}

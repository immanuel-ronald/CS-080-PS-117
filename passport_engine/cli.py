"""Command-line entry point and in-memory report pipeline."""
import argparse
import csv
from pathlib import Path

from .calendar_utils import parse_datetime
from .engine import Engine
from .events import process_event
from .fees import calculate_refund
from .io_parsers import load_inputs
from .reports import allocation, finish, line


def run_pipeline(centres, apps, events=None, docs=None, as_of=None):
    calendar, applications, timeline, errors = load_inputs(centres, apps, events, docs)
    engine = Engine(calendar)
    validation = []
    if as_of is None and applications:
        as_of = max(app.applied_at for app in applications.values())
    for app in applications.values():
        if app.applied_at > as_of:
            errors.append(line(app.app_id, "application after batch time"))
            continue
        engine.add_application(app)
        v = app.validation
        validation.append(line(app.app_id, v.status, v.mode, v.score, ",".join(v.gaps)))
    if as_of is not None:
        engine.allocate_batch(as_of)
    allocations = [allocation(app) for app in engine.apps.values()]
    refunds = {}
    for event in sorted(timeline, key=lambda e: (e.event_time, e.order)):
        if as_of and event.event_time < as_of:
            errors.append(line(event.app_id, event.event_time, "event before batch time"))
            continue
        app = engine.apps.get(event.app_id)
        booking = app.booking if app else None
        process_event(engine, event)
        if event.event_type == "CANCEL" and booking and app.status == "CANCELLED":
            refunds[app.app_id] = calculate_refund(app.fee, booking.start_dt, event.event_time)
    return finish(engine, validation, allocations, refunds, errors)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Allocate passport appointments and write centre reports.")
    parser.add_argument("--centres", required=True)
    parser.add_argument("--apps", required=True)
    parser.add_argument("--docs")
    parser.add_argument("--events")
    parser.add_argument("--as-of", type=parse_datetime, help="Batch time (default: latest application timestamp)")
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)
    try:
        reports = run_pipeline(args.centres, args.apps, args.events, args.docs, args.as_of)
        args.out.mkdir(parents=True, exist_ok=True)
        for name, content in reports.items():
            (args.out / name).write_text(content, encoding="utf-8")
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(f"Wrote {len(reports)} reports to {args.out}")
    return 0

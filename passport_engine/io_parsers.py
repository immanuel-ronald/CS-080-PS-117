"""Read the project CSV formats and retain diagnostics for individual bad rows."""
import csv
from pathlib import Path

from .calendar_utils import is_working_day, parse_date, parse_datetime, parse_time
from .models import Application, Document, Event
from .slots import DayPlan


def read_rows(path, required, consume, errors):
    if path is None:
        return
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        missing = set(required.split()) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("unexpected number of fields")
                row = {key: value.strip() for key, value in row.items()}
                if any(not row[key] for key in required.split()):
                    raise ValueError("empty required field")
                consume(row)
            except ValueError as exc:
                errors.append(f"{Path(path).name} | {reader.line_num} | {exc}")


def flag(value):
    if value.upper() in {"Y", "YES", "TRUE", "1"}:
        return True
    if value.upper() in {"", "N", "NO", "FALSE", "0"}:
        return False
    raise ValueError(f"invalid flag {value!r}")


def document(kind, status, expiry=""):
    if not kind or status.upper() not in {"V", "S"}:
        raise ValueError("document requires a type and V or S status")
    return Document(kind.upper(), status.upper(), parse_date(expiry) if expiry else None)


def load_inputs(centres, applications, events, documents):
    calendar, apps, timeline, errors = {}, {}, [], []

    def centre(row):
        cid = row["centre_id"]
        day = parse_date(row["date"])
        capacity = int(row["slot_capacity"])
        total = int(row["day_capacity"]) if row.get("day_capacity") else None
        if capacity < 0 or (total is not None and total < 0):
            raise ValueError("negative capacity")
        if not is_working_day(day) or (cid, day) in calendar:
            raise ValueError("non-working or duplicate centre day")
        calendar[cid, day] = DayPlan(cid, day, capacity, total)

    def application(row):
        aid = row["app_id"]
        if aid in apps:
            raise ValueError(f"duplicate application {aid}")
        pages = int(row["booklet_pages"])
        if pages not in (36, 60):
            raise ValueError("booklet_pages must be 36 or 60")
        inline = []
        for item in filter(None, row.get("documents", "").split(";")):
            parts = [s.strip() for s in item.split(":")]
            if len(parts) not in (2, 3):
                raise ValueError("expected TYPE:STATUS[:YYYY-MM-DD] in documents")
            inline.append(document(*parts))
        apps[aid] = Application(
            aid, parse_date(row["dob"]), row["service_type"].upper(), pages, row["centre_id"],
            parse_datetime(row["application_time"]), name=row.get("name", ""),
            differently_abled=flag(row.get("differently_abled", "")),
            aadhaar_verified=row.get("aadhaar_status", "").upper() == "VERIFIED",
            pref_time=parse_time(row["preferred_time"]) if row.get("preferred_time") else None,
            address_changed=flag(row.get("address_changed", "")), lost_damaged=flag(row.get("lost_damaged", "")),
            passport_expiry=parse_date(row["passport_expiry"]) if row.get("passport_expiry") else None,
            channel=(row.get("channel") or "ONLINE").upper(), documents=inline, order=len(apps))

    def attach(row):
        if row["app_id"] not in apps:
            raise ValueError(f"unknown application {row['app_id']}")
        apps[row["app_id"]].documents.append(document(row["doc_type"], row["status"], row.get("validity_date", "")))

    def event(row):
        timeline.append(Event(parse_datetime(row["event_time"]), row["event_type"].upper(), row["app_id"],
                              row.get("arg1"), row.get("arg2"), row.get("arg3"), len(timeline)))

    read_rows(centres, "centre_id date slot_capacity", centre, errors)
    read_rows(applications, "app_id dob service_type booklet_pages centre_id application_time", application, errors)
    read_rows(documents, "app_id doc_type status", attach, errors)
    read_rows(events, "event_time event_type app_id", event, errors)
    return calendar, apps, timeline, errors

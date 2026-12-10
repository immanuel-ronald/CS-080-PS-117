from datetime import date, datetime, timedelta

from passport_engine.calendar_utils import is_working_day
from passport_engine.engine import Engine
from passport_engine.models import Application, Document
from passport_engine.slots import DayPlan


TODAY = datetime(2026, 11, 6, 12)


def good_docs():
    return [Document(kind, "V") for kind in ("AADHAAR", "BIRTH_CERTIFICATE", "PHOTO")]


def make_app(app_id="A1", *, dob="1990-01-01", applied="2026-11-06 10:00",
             service="NORMAL", docs=None, **fields):
    return Application(app_id, date.fromisoformat(dob), service, 36, "C01",
                       datetime.fromisoformat(applied), documents=good_docs() if docs is None else docs,
                       **fields)


def make_engine(slot_cap=10, days=None):
    if days is None:
        days = (TODAY.date() + timedelta(days=i) for i in range(1, 46))
        days = [day for day in days if is_working_day(day)]
    return Engine({("C01", day): DayPlan("C01", day, slot_cap) for day in days})

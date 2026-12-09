"""Data models for the Passport and Visa Appointment Engine."""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import List, Optional


@dataclass
class Document:
    doc_type: str
    status: str
    validity_date: Optional[date] = None


@dataclass
class ValidationResult:
    status: str
    score: int = 0
    mode: str = "SKIP"
    gaps: List[str] = field(default_factory=list)


@dataclass
class Fee:
    base: int = 0
    discount: int = 0
    penalty: int = 0
    tatkal: int = 0
    total: int = 0


@dataclass
class Booking:
    centre_id: str
    day: date
    slot_idx: int
    start: time
    pool: str
    status: str
    category: str
    reason: str

    @property
    def start_dt(self) -> datetime:
        return datetime.combine(self.day, self.start)


@dataclass
class Application:
    app_id: str
    dob: date
    service: str
    booklet_pages: int
    centre_id: str
    applied_at: datetime

    name: str = ""
    differently_abled: bool = False
    aadhaar_verified: bool = True
    pref_time: Optional[time] = None
    address_changed: bool = False
    lost_damaged: bool = False
    passport_expiry: Optional[date] = None
    channel: str = "ONLINE"
    documents: List[Document] = field(default_factory=list)

    order: int = 0
    queue_time: Optional[datetime] = None
    status: str = "NEW"
    reject_reason: str = ""
    note: str = ""
    validation: Optional[ValidationResult] = None
    fee: Optional[Fee] = None
    booking: Optional[Booking] = None

    reschedule_count: int = 0
    no_show_count: int = 0
    no_show_at: Optional[datetime] = None
    rebook_count: int = 0


@dataclass
class Event:
    event_time: datetime
    event_type: str
    app_id: str
    arg1: Optional[str] = None
    arg2: Optional[str] = None
    arg3: Optional[str] = None
    order: int = 0

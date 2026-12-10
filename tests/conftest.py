import pytest

from passport_engine import calendar_utils


@pytest.fixture(autouse=True)
def isolated_holidays(monkeypatch):
    monkeypatch.setattr(calendar_utils, "HOLIDAYS", calendar_utils.HOLIDAYS.copy())

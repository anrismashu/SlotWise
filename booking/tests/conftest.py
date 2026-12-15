from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from accounts.models import User
from booking.models import AvailabilityRule, Business, Resource, Service

IST = ZoneInfo("Asia/Kolkata")


def future_day(weekday: int = 0, min_days_ahead: int = 7) -> date:
    """A date at least `min_days_ahead` away that falls on the given weekday (0 = Monday)."""
    day = date.today() + timedelta(days=min_days_ahead)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=IST)


@pytest.fixture
def owner(db):
    return User.objects.create_user("owner", "owner@example.com", "pass-12345-x", is_staff=True)


@pytest.fixture
def customer(db):
    return User.objects.create_user("alice", "alice@example.com", "pass-12345-x")


@pytest.fixture
def other_customer(db):
    return User.objects.create_user("bob", "bob@example.com", "pass-12345-x")


@pytest.fixture
def business(owner):
    return Business.objects.create(owner=owner, name="Test Club", slug="test-club", cancellation_hours=4)


@pytest.fixture
def resource(business):
    res = Resource.objects.create(business=business, name="Court 1")
    for weekday in range(7):
        AvailabilityRule.objects.create(resource=res, weekday=weekday, start_time=time(9), end_time=time(12))
    return res


@pytest.fixture
def service(business):
    return Service.objects.create(business=business, name="1 hour", duration_minutes=60, price_paise=40000)

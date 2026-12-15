import pytest

from booking.models import AvailabilityException, Booking
from booking.services import create_booking, get_slots

from .conftest import at, future_day


def test_slots_follow_opening_hours(resource, service):
    day = future_day()
    starts = [s.hour for s, _ in get_slots(resource, service, day)]
    assert starts == [9, 10, 11]  # 09:00-12:00 in hourly slots


def test_shorter_service_gives_more_slots(resource, business):
    from booking.models import Service

    half_hour = Service.objects.create(business=business, name="30 min", duration_minutes=30)
    assert len(get_slots(resource, half_hour, future_day())) == 6


def test_booked_slot_disappears_and_cancelled_slot_returns(resource, service, customer):
    day = future_day()
    booking = create_booking(customer=customer, resource=resource, service=service, start_at=at(day, 10))
    assert [s.hour for s, _ in get_slots(resource, service, day)] == [9, 11]

    booking.status = Booking.Status.CANCELLED
    booking.save()
    assert [s.hour for s, _ in get_slots(resource, service, day)] == [9, 10, 11]


def test_closed_day_has_no_slots(resource, service):
    day = future_day()
    AvailabilityException.objects.create(resource=resource, date=day, reason="Holiday")
    assert get_slots(resource, service, day) == []


def test_past_slots_are_hidden(resource, service):
    from datetime import date

    assert get_slots(resource, service, date(2020, 1, 6)) == []


def test_booking_creates_confirmation_email(resource, service, customer, django_capture_on_commit_callbacks, mailoutbox):
    with django_capture_on_commit_callbacks(execute=True):
        create_booking(customer=customer, resource=resource, service=service, start_at=at(future_day(), 9))
    assert len(mailoutbox) == 1
    assert "Booking confirmed" in mailoutbox[0].subject
    assert mailoutbox[0].to == ["alice@example.com"]

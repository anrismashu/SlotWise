from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from booking.models import Booking
from booking.services import BookingError, SlotUnavailable, cancel_booking, create_booking

from .conftest import at, future_day


def test_cannot_double_book_same_slot(resource, service, customer, other_customer):
    start = at(future_day(), 10)
    create_booking(customer=customer, resource=resource, service=service, start_at=start)
    with pytest.raises(SlotUnavailable):
        create_booking(customer=other_customer, resource=resource, service=service, start_at=start)


def test_database_itself_rejects_overlaps(resource, service, customer):
    """Bypass the service layer entirely: the constraint must still hold."""
    day = future_day()
    Booking.objects.create(resource=resource, service=service, customer=customer, start_at=at(day, 9), end_at=at(day, 10))
    with pytest.raises(IntegrityError), transaction.atomic():
        Booking.objects.create(resource=resource, service=service, customer=customer, start_at=at(day, 9, 30), end_at=at(day, 10, 30))


def test_back_to_back_bookings_are_allowed(resource, service, customer):
    day = future_day()
    create_booking(customer=customer, resource=resource, service=service, start_at=at(day, 9))
    create_booking(customer=customer, resource=resource, service=service, start_at=at(day, 10))
    assert Booking.objects.count() == 2


def test_rejects_times_outside_opening_hours(resource, service, customer):
    with pytest.raises(BookingError):
        create_booking(customer=customer, resource=resource, service=service, start_at=at(future_day(), 20))


def test_rejects_off_grid_start_time(resource, service, customer):
    with pytest.raises(BookingError):
        create_booking(customer=customer, resource=resource, service=service, start_at=at(future_day(), 9, 30))


def test_rejects_past_time(resource, service, customer):
    with pytest.raises(BookingError):
        create_booking(customer=customer, resource=resource, service=service, start_at=timezone.now() - timedelta(hours=1))


def test_rejects_service_from_another_business(resource, customer, owner):
    from booking.models import Business, Service

    other = Business.objects.create(owner=owner, name="Other", slug="other")
    foreign_service = Service.objects.create(business=other, name="x", duration_minutes=60)
    with pytest.raises(BookingError):
        create_booking(customer=customer, resource=resource, service=foreign_service, start_at=at(future_day(), 9))


def test_customer_cannot_cancel_inside_window_but_owner_can(resource, service, customer):
    start = timezone.now() + timedelta(hours=2)  # inside the 4h window
    booking = Booking.objects.create(
        resource=resource, service=service, customer=customer, start_at=start, end_at=start + timedelta(hours=1)
    )
    with pytest.raises(BookingError):
        cancel_booking(booking=booking, cancelled_by_owner=False)
    cancelled = cancel_booking(booking=booking, cancelled_by_owner=True)
    assert cancelled.status == Booking.Status.CANCELLED


def test_customer_can_cancel_outside_window(resource, service, customer):
    booking = create_booking(customer=customer, resource=resource, service=service, start_at=at(future_day(), 9))
    assert cancel_booking(booking=booking, cancelled_by_owner=False).status == Booking.Status.CANCELLED

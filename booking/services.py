"""Business logic lives here (not in views), so it is easy to test and reuse."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from .emails import send_booking_confirmation
from .models import Booking, Resource, Service


class BookingError(Exception):
    """The request is invalid (past time, wrong service, outside opening hours...)."""


class SlotUnavailable(BookingError):
    """Someone else already holds that time."""


def _candidate_slots(resource: Resource, service: Service, day: date):
    """All slots the business *offers* on `day`, ignoring existing bookings."""
    tz = ZoneInfo(resource.business.timezone)
    if resource.exceptions.filter(date=day).exists():
        return []
    duration = timedelta(minutes=service.duration_minutes)
    slots = []
    for rule in resource.rules.filter(weekday=day.weekday()).order_by("start_time"):
        cursor = datetime.combine(day, rule.start_time, tzinfo=tz)
        window_end = datetime.combine(day, rule.end_time, tzinfo=tz)
        while cursor + duration <= window_end:
            slots.append((cursor, cursor + duration))
            cursor += duration
    return slots


def get_slots(resource: Resource, service: Service, day: date):
    """Free (start, end) pairs on `day`, in the business's timezone, excluding the past."""
    candidates = _candidate_slots(resource, service, day)
    if not candidates:
        return []
    first_start, last_end = candidates[0][0], candidates[-1][1]
    busy = list(
        Booking.objects.filter(resource=resource, start_at__lt=last_end, end_at__gt=first_start)
        .exclude(status=Booking.Status.CANCELLED)
        .values_list("start_at", "end_at")
    )
    now = timezone.now()
    return [
        (start, end)
        for start, end in candidates
        if start > now and not any(b_start < end and b_end > start for b_start, b_end in busy)
    ]


def _check_idempotent_replay(customer, idempotency_key: str, resource: Resource, service: Service, start_at: datetime):
    existing = (
        Booking.objects.filter(customer=customer, idempotency_key=idempotency_key)
        .select_related("resource__business", "service")
        .first()
    )
    if not existing:
        return None
    if (
        existing.resource_id != resource.id
        or existing.service_id != service.id
        or existing.start_at != start_at
    ):
        raise BookingError("Idempotency-Key was already used with different booking details.")
    return existing


def create_booking(
    *,
    customer,
    resource: Resource,
    service: Service,
    start_at: datetime,
    idempotency_key: str | None = None,
) -> Booking:
    clean_key = idempotency_key.strip() if idempotency_key else None
    if clean_key == "":
        clean_key = None

    if clean_key:
        existing = _check_idempotent_replay(customer, clean_key, resource, service, start_at)
        if existing:
            return existing

    if service.business_id != resource.business_id:
        raise BookingError("This service does not belong to that business.")
    if not (resource.is_active and service.is_active and resource.business.is_active):
        raise BookingError("This resource or service is not available.")
    if start_at <= timezone.now():
        raise BookingError("You cannot book a time in the past.")

    tz = ZoneInfo(resource.business.timezone)
    local_day = start_at.astimezone(tz).date()
    match = [pair for pair in _candidate_slots(resource, service, local_day) if pair[0] == start_at]
    if not match:
        raise BookingError("That is not a bookable start time for this service.")
    start, end = match[0]

    try:
        with transaction.atomic():
            booking = Booking.objects.create(
                resource=resource,
                service=service,
                customer=customer,
                start_at=start,
                end_at=end,
                price_paise=service.price_paise,
                idempotency_key=clean_key,
            )
    except IntegrityError as exc:
        if clean_key:
            existing = _check_idempotent_replay(customer, clean_key, resource, service, start_at)
            if existing:
                return existing
        # Only the overlap constraint means "someone beat you to it"; anything else is a real bug.
        if "booking_no_overlap" in str(exc):
            raise SlotUnavailable("That time slot has just been taken.") from exc
        raise

    transaction.on_commit(lambda: send_booking_confirmation(booking))
    return booking


def cancel_booking(*, booking: Booking, cancelled_by_owner: bool) -> Booking:
    if booking.status != Booking.Status.CONFIRMED:
        raise BookingError("Only confirmed bookings can be cancelled.")
    now = timezone.now()
    if booking.start_at <= now:
        raise BookingError("This booking has already started.")
    if not cancelled_by_owner:
        deadline = booking.start_at - timedelta(hours=booking.resource.business.cancellation_hours)
        if now > deadline:
            raise BookingError(
                f"Free cancellation closed {booking.resource.business.cancellation_hours} hours before the start."
            )
    booking.status = Booking.Status.CANCELLED
    booking.cancelled_at = now
    booking.save(update_fields=["status", "cancelled_at"])
    return booking


def reschedule_booking(*, booking: Booking, new_start_at: datetime, by_owner: bool) -> Booking:
    """Atomically cancel the old booking and claim the new slot; rolls back if the new slot is taken."""
    if booking.status != Booking.Status.CONFIRMED:
        raise BookingError("Only confirmed bookings can be rescheduled.")
    now = timezone.now()
    if booking.start_at <= now:
        raise BookingError("This booking has already started.")
    if not by_owner:
        deadline = booking.start_at - timedelta(hours=booking.resource.business.cancellation_hours)
        if now > deadline:
            raise BookingError(
                f"Rescheduling closed {booking.resource.business.cancellation_hours} hours before the start."
            )
    if new_start_at <= now:
        raise BookingError("You cannot reschedule to a time in the past.")
    if new_start_at == booking.start_at:
        raise BookingError("Choose a different start time to reschedule.")

    resource = booking.resource
    service = booking.service
    if not (resource.is_active and service.is_active and resource.business.is_active):
        raise BookingError("This resource or service is not available.")

    tz = ZoneInfo(resource.business.timezone)
    local_day = new_start_at.astimezone(tz).date()
    match = [pair for pair in _candidate_slots(resource, service, local_day) if pair[0] == new_start_at]
    if not match:
        raise BookingError("That is not a bookable start time for this service.")
    start, end = match[0]

    try:
        with transaction.atomic():
            booking.status = Booking.Status.CANCELLED
            booking.cancelled_at = now
            booking.save(update_fields=["status", "cancelled_at"])
            new_booking = Booking.objects.create(
                resource=resource,
                service=service,
                customer=booking.customer,
                start_at=start,
                end_at=end,
                price_paise=booking.price_paise,
            )
    except IntegrityError as exc:
        booking.refresh_from_db()
        if "booking_no_overlap" in str(exc):
            raise SlotUnavailable("That time slot has just been taken.") from exc
        raise

    transaction.on_commit(lambda: send_booking_confirmation(new_booking))
    return new_booking
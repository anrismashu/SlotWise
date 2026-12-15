from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.core.mail import EmailMessage


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def build_booking_ics(booking) -> str:
    """Generate an RFC 5545 .ics calendar invite in pure Python."""
    start_utc = booking.start_at.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    end_utc = booking.end_at.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stamp_utc = booking.created_at.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    summary = _ics_escape(f"{booking.service.name} - {booking.resource.business.name}")
    location = _ics_escape(f"{booking.resource.name}, {booking.resource.business.name}")
    description = _ics_escape(
        f"Booked via SlotWise. Price: Rs {booking.price_paise / 100:.2f} (pay at venue)."
    )
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SlotWise//Booking Platform//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:slotwise-booking-{booking.pk}@slotwise.local",
        f"DTSTAMP:{stamp_utc}",
        f"DTSTART:{start_utc}",
        f"DTEND:{end_utc}",
        f"SUMMARY:{summary}",
        f"LOCATION:{location}",
        f"DESCRIPTION:{description}",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines)


def send_booking_confirmation(booking):
    """Prints to the console in dev; goes out via SMTP (e.g. Brevo) when EMAIL_* env vars are set."""
    if not booking.customer.email:
        return
    tz = ZoneInfo(booking.resource.business.timezone)
    when = booking.start_at.astimezone(tz).strftime("%A, %d %B %Y at %H:%M")
    email = EmailMessage(
        subject=f"Booking confirmed: {booking.resource.business.name}",
        body=(
            f"Hi {booking.customer.username},\n\n"
            f"Your booking is confirmed.\n"
            f"What: {booking.service.name} on {booking.resource.name}\n"
            f"When: {when} ({booking.resource.business.timezone})\n"
            f"Price: Rs {booking.price_paise / 100:.2f} (pay at the venue)\n\n"
            f"Free cancellation up to {booking.resource.business.cancellation_hours} hours before the start.\n"
            f"A calendar invite (.ics) is attached."
        ),
        from_email=None,
        to=[booking.customer.email],
    )
    email.attach(
        filename=f"slotwise-booking-{booking.pk}.ics",
        content=build_booking_ics(booking),
        mimetype="text/calendar; charset=utf-8; method=PUBLISH",
    )
    email.send(fail_silently=True)  # a mail outage must never undo a valid booking
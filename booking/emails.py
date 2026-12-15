from zoneinfo import ZoneInfo

from django.core.mail import send_mail


def send_booking_confirmation(booking):
    """Prints to the console in dev; goes out via SMTP (e.g. Brevo) when EMAIL_* env vars are set."""
    if not booking.customer.email:
        return
    tz = ZoneInfo(booking.resource.business.timezone)
    when = booking.start_at.astimezone(tz).strftime("%A, %d %B %Y at %H:%M")
    send_mail(
        subject=f"Booking confirmed: {booking.resource.business.name}",
        message=(
            f"Hi {booking.customer.username},\n\n"
            f"Your booking is confirmed.\n"
            f"What: {booking.service.name} on {booking.resource.name}\n"
            f"When: {when} ({booking.resource.business.timezone})\n"
            f"Price: Rs {booking.price_paise / 100:.2f} (pay at the venue)\n\n"
            f"Free cancellation up to {booking.resource.business.cancellation_hours} hours before the start."
        ),
        from_email=None,
        recipient_list=[booking.customer.email],
        fail_silently=True,  # a mail outage must never undo a valid booking
    )

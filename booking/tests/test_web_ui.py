from django.test import Client

from booking.models import Booking

from .conftest import at, future_day


def test_home_and_business_page_render(business, resource, service):
    client = Client()
    home = client.get("/")
    assert home.status_code == 200
    assert "Test Club" in home.content.decode()

    book_page = client.get(f"/book/{business.slug}/")
    assert book_page.status_code == 200
    assert "Court 1" in book_page.content.decode()


def test_htmx_slots_partial_returns_free_slots(business, resource, service):
    day = future_day()
    client = Client()
    resp = client.get(
        f"/book/{business.slug}/slots/",
        {"resource": resource.id, "service": service.id, "date": day.isoformat()},
    )
    assert resp.status_code == 200
    html = resp.content.decode()
    assert "09:00" in html and "10:00" in html


def test_web_booking_ics_and_cancel_flow(business, resource, service, customer):
    day = future_day()
    client = Client()
    client.force_login(customer)

    resp = client.post(
        f"/book/{business.slug}/confirm/",
        {
            "resource": resource.id,
            "service": service.id,
            "start_at": at(day, 9).isoformat(),
            "idempotency_key": "web-idem-1",
        },
        follow=True,
    )
    assert resp.status_code == 200
    assert Booking.objects.count() == 1
    booking = Booking.objects.first()

    ics = client.get(f"/my-bookings/{booking.pk}/ics/")
    assert ics.status_code == 200
    assert "BEGIN:VEVENT" in ics.content.decode()

    cancel = client.post(f"/my-bookings/{booking.pk}/cancel/", follow=True)
    assert cancel.status_code == 200
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CANCELLED
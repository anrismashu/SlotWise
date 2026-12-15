import pytest
from rest_framework.test import APIClient

from booking.models import Booking
from booking.services import create_booking

from .conftest import at, future_day


def auth(client, username, password="pass-12345-x"):
    token = client.post("/api/auth/token/", {"username": username, "password": password}).json()["token"]
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    return client


def test_health_endpoint(db):
    resp = APIClient().get("/health/")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_confirmation_email_attaches_ics_file(resource, service, customer, django_capture_on_commit_callbacks, mailoutbox):
    with django_capture_on_commit_callbacks(execute=True):
        booking = create_booking(customer=customer, resource=resource, service=service, start_at=at(future_day(), 9))
    assert len(mailoutbox) == 1
    assert len(mailoutbox[0].attachments) == 1
    filename, content, mimetype = mailoutbox[0].attachments[0]
    assert filename == f"slotwise-booking-{booking.pk}.ics"
    assert "BEGIN:VEVENT" in content
    assert "text/calendar" in mimetype


def test_ics_download_endpoint(resource, service, customer):
    alice = auth(APIClient(), "alice")
    booking_id = alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()},
        format="json",
    ).json()["id"]
    resp = alice.get(f"/api/bookings/{booking_id}/ics/")
    assert resp.status_code == 200
    assert "BEGIN:VCALENDAR" in resp.content.decode()


def test_idempotency_key_replays_original_booking(resource, service, customer):
    alice = auth(APIClient(), "alice")
    payload = {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()}
    headers = {"HTTP_IDEMPOTENCY_KEY": "req-abc-123"}

    first = alice.post("/api/bookings/", payload, format="json", **headers)
    second = alice.post("/api/bookings/", payload, format="json", **headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert Booking.objects.count() == 1


def test_idempotency_key_rejects_mismatched_payload(resource, service, customer):
    alice = auth(APIClient(), "alice")
    day = future_day()
    headers = {"HTTP_IDEMPOTENCY_KEY": "req-mismatch-1"}

    assert alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(day, 9).isoformat()},
        format="json",
        **headers,
    ).status_code == 201

    resp = alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(day, 10).isoformat()},
        format="json",
        **headers,
    )
    assert resp.status_code == 400


def test_atomic_reschedule_succeeds_and_frees_old_slot(resource, service, customer):
    day = future_day()
    alice = auth(APIClient(), "alice")
    original_id = alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(day, 9).isoformat()},
        format="json",
    ).json()["id"]

    rescheduled = alice.post(
        f"/api/bookings/{original_id}/reschedule/",
        {"start_at": at(day, 10).isoformat()},
        format="json",
    )
    assert rescheduled.status_code == 201
    assert Booking.objects.get(pk=original_id).status == Booking.Status.CANCELLED
    assert Booking.objects.get(pk=rescheduled.json()["id"]).status == Booking.Status.CONFIRMED


def test_atomic_reschedule_rolls_back_when_new_slot_is_taken(resource, service, customer, other_customer):
    day = future_day()
    alice = auth(APIClient(), "alice")
    bob = auth(APIClient(), "bob")

    alice_id = alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(day, 9).isoformat()},
        format="json",
    ).json()["id"]
    bob.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(day, 10).isoformat()},
        format="json",
    )

    conflict = alice.post(
        f"/api/bookings/{alice_id}/reschedule/",
        {"start_at": at(day, 10).isoformat()},
        format="json",
    )
    assert conflict.status_code == 409
    assert Booking.objects.get(pk=alice_id).status == Booking.Status.CONFIRMED
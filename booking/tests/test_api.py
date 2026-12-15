import pytest
from rest_framework.test import APIClient

from booking.models import Booking

from .conftest import at, future_day


@pytest.fixture
def api(db):
    return APIClient()


def auth(client, username, password="pass-12345-x"):
    token = client.post("/api/auth/token/", {"username": username, "password": password}).json()["token"]
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    return client


def test_register_then_login(api):
    resp = api.post("/api/auth/register/", {"username": "newbie", "email": "n@example.com", "password": "Str0ng-pass-99"})
    assert resp.status_code == 201
    assert "password" not in resp.json()
    assert api.post("/api/auth/token/", {"username": "newbie", "password": "Str0ng-pass-99"}).status_code == 200


def test_register_rejects_weak_password(api):
    resp = api.post("/api/auth/register/", {"username": "x", "email": "x@example.com", "password": "123"})
    assert resp.status_code == 400


def test_public_can_browse_businesses_and_slots(api, resource, service):
    biz = api.get("/api/businesses/").json()["results"][0]
    assert biz["slug"] == "test-club" and len(biz["resources"]) == 1
    day = future_day()
    resp = api.get(f"/api/resources/{resource.id}/slots/", {"service": service.id, "date": day.isoformat()})
    assert resp.status_code == 200
    assert len(resp.json()["slots"]) == 3
    assert resp.json()["slots"][0]["start_at"].endswith("+05:30")


def test_booking_requires_login(api, resource, service):
    resp = api.post("/api/bookings/", {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()})
    assert resp.status_code == 401


def test_full_booking_flow_and_conflict(api, resource, service, customer, other_customer):
    payload = {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()}

    alice = auth(APIClient(), "alice")
    created = alice.post("/api/bookings/", payload, format="json")
    assert created.status_code == 201 and created.json()["status"] == "CONFIRMED"

    bob = auth(APIClient(), "bob")
    assert bob.post("/api/bookings/", payload, format="json").status_code == 409

    assert alice.get("/api/bookings/").json()["count"] == 1
    assert bob.get("/api/bookings/").json()["count"] == 0  # bob cannot see alice's booking


def test_users_cannot_cancel_other_peoples_bookings(resource, service, customer, other_customer):
    payload = {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()}
    alice = auth(APIClient(), "alice")
    booking_id = alice.post("/api/bookings/", payload, format="json").json()["id"]

    bob = auth(APIClient(), "bob")
    assert bob.post(f"/api/bookings/{booking_id}/cancel/").status_code == 404

    assert alice.post(f"/api/bookings/{booking_id}/cancel/").status_code == 200
    assert Booking.objects.get(pk=booking_id).status == "CANCELLED"


def test_owner_sees_bookings_for_their_business(resource, service, customer, owner):
    payload = {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9).isoformat()}
    auth(APIClient(), "alice").post("/api/bookings/", payload, format="json")
    assert auth(APIClient(), "owner").get("/api/bookings/").json()["count"] == 1


def test_invalid_start_time_returns_400(resource, service, customer):
    alice = auth(APIClient(), "alice")
    resp = alice.post(
        "/api/bookings/",
        {"resource": resource.id, "service": service.id, "start_at": at(future_day(), 9, 30).isoformat()},
        format="json",
    )
    assert resp.status_code == 400

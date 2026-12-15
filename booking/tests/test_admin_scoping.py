import pytest
from django.test import Client

from accounts.models import User
from booking.models import Business


def test_owner_only_sees_own_businesses_in_admin(owner, business):
    rival = User.objects.create_user("rival", "r@example.com", "pass-12345-x", is_staff=True)
    Business.objects.create(owner=rival, name="Rival Club", slug="rival-club")

    from django.contrib.auth.models import Permission

    owner.user_permissions.set(Permission.objects.filter(content_type__app_label="booking"))
    client = Client()
    client.force_login(owner)
    page = client.get("/admin/booking/business/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "Test Club" in html
    assert "Rival Club" not in html

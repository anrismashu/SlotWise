from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection

from accounts.models import User
from booking.models import Booking
from booking.services import SlotUnavailable, create_booking

from .conftest import at, future_day

THREADS = 20


@pytest.mark.django_db(transaction=True)
def test_twenty_simultaneous_requests_one_winner(resource, service):
    users = [User.objects.create_user(f"user{i}", f"user{i}@example.com", "pass-12345-x") for i in range(THREADS)]
    start = at(future_day(), 10)

    def attempt(user):
        try:
            create_booking(customer=user, resource=resource, service=service, start_at=start)
            return "won"
        except SlotUnavailable:
            return "lost"
        finally:
            connection.close()  # each thread owns its own DB connection

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(attempt, users))

    assert results.count("won") == 1
    assert results.count("lost") == THREADS - 1
    assert Booking.objects.filter(resource=resource, start_at=start).count() == 1

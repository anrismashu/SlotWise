from datetime import time

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from accounts.models import User
from booking.models import AvailabilityRule, Business, Resource, Service


class Command(BaseCommand):
    help = "Create demo data and a 'Business Owners' group. DEMO ONLY: never run in production."

    def handle(self, *args, **options):
        group, _ = Group.objects.get_or_create(name="Business Owners")
        group.permissions.set(Permission.objects.filter(content_type__app_label="booking"))

        owner, created = User.objects.get_or_create(username="owner", defaults={"email": "owner@example.com", "is_staff": True})
        if created:
            owner.set_password("owner12345")
            owner.save()
        owner.groups.add(group)

        customer, created = User.objects.get_or_create(username="demo", defaults={"email": "demo@example.com"})
        if created:
            customer.set_password("demo12345")
            customer.save()

        biz, _ = Business.objects.get_or_create(
            slug="smash-badminton",
            defaults={"owner": owner, "name": "Smash Badminton Club", "timezone": "Asia/Kolkata", "cancellation_hours": 4},
        )
        Service.objects.get_or_create(business=biz, name="1 hour court", defaults={"duration_minutes": 60, "price_paise": 40000})
        Service.objects.get_or_create(business=biz, name="30 min practice", defaults={"duration_minutes": 30, "price_paise": 22000})
        for name in ("Court 1", "Court 2"):
            court, _ = Resource.objects.get_or_create(business=biz, name=name)
            if not court.rules.exists():
                for weekday in range(7):
                    AvailabilityRule.objects.create(resource=court, weekday=weekday, start_time=time(6), end_time=time(22))

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("Owner (admin):  owner / owner12345   -> /admin/")
        self.stdout.write("Customer (API): demo / demo12345     -> POST /api/auth/token/")

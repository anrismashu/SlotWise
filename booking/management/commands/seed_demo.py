from datetime import time

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from accounts.models import User
from booking.models import AvailabilityRule, Business, Resource, Service

DEMO_VENUES = [
    {
        "slug": "smash-badminton",
        "name": "Smash Badminton Club",
        "timezone": "Asia/Kolkata",
        "cancellation_hours": 4,
        "services": [
            ("1 hour court", 60, 40000),
            ("30 min practice", 30, 22000),
        ],
        "resources": ["Court 1", "Court 2"],
        "hours": (time(6), time(22)),
    },
    {
        "slug": "apex-focus-studios",
        "name": "Apex Focus Studios",
        "timezone": "Asia/Kolkata",
        "cancellation_hours": 6,
        "services": [
            ("Studio session (1 hr)", 60, 80000),
            ("Deep-work block (2 hr)", 120, 145000),
        ],
        "resources": ["Podcast Room A", "Boardroom B"],
        "hours": (time(9), time(21)),
    },
    {
        "slug": "crown-grooming-lounge",
        "name": "Crown Grooming Lounge",
        "timezone": "Asia/Kolkata",
        "cancellation_hours": 2,
        "services": [
            ("Precision Haircut", 30, 35000),
            ("Haircut + Beard Styling", 60, 65000),
        ],
        "resources": ["Chair 1 — Arjun", "Chair 2 — Maya"],
        "hours": (time(10), time(20)),
    },
]


class Command(BaseCommand):
    help = "Create multi-venue demo data and a 'Business Owners' group."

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

        for venue in DEMO_VENUES:
            biz, _ = Business.objects.get_or_create(
                slug=venue["slug"],
                defaults={
                    "owner": owner,
                    "name": venue["name"],
                    "timezone": venue["timezone"],
                    "cancellation_hours": venue["cancellation_hours"],
                },
            )
            for svc_name, duration, price in venue["services"]:
                Service.objects.get_or_create(
                    business=biz,
                    name=svc_name,
                    defaults={"duration_minutes": duration, "price_paise": price},
                )
            open_time, close_time = venue["hours"]
            for res_name in venue["resources"]:
                res, _ = Resource.objects.get_or_create(business=biz, name=res_name)
                if not res.rules.exists():
                    for weekday in range(7):
                        AvailabilityRule.objects.create(
                            resource=res, weekday=weekday, start_time=open_time, end_time=close_time
                        )

        self.stdout.write(self.style.SUCCESS("Multi-venue demo data ready (3 businesses)."))
        self.stdout.write("Owner (admin):  owner / owner12345   -> /admin/")
        self.stdout.write("Customer (web): demo / demo12345     -> /login/")
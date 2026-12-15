import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User

from .emails import build_booking_ics
from .models import Booking, Business, Resource, Service
from .services import (
    BookingError,
    SlotUnavailable,
    cancel_booking,
    create_booking,
    get_slots,
    reschedule_booking,
)


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email", "phone")

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


def _quick_dates(default_day: date, count: int = 7):
    today = date.today()
    return [
        {
            "iso": (today + timedelta(days=i)).isoformat(),
            "weekday": (today + timedelta(days=i)).strftime("%a"),
            "day_num": (today + timedelta(days=i)).strftime("%d"),
            "month": (today + timedelta(days=i)).strftime("%b"),
            "is_default": (today + timedelta(days=i)) == default_day,
        }
        for i in range(count)
    ]


def _group_slots(raw_slots, tz: ZoneInfo, fmt: str):
    groups = {"Morning": [], "Afternoon": [], "Evening": []}
    for start, end in raw_slots:
        local_start = start.astimezone(tz)
        local_end = end.astimezone(tz)
        if fmt == "12":
            label = f"{local_start:%I:%M %p}"
            range_label = f"{local_start:%I:%M %p} – {local_end:%I:%M %p}"
        else:
            label = f"{local_start:%H:%M}"
            range_label = f"{local_start:%H:%M} – {local_end:%H:%M}"

        slot_data = {
            "label": label,
            "range_label": range_label,
            "start_iso": local_start.isoformat(),
            "idempotency_key": str(uuid.uuid4()),
        }
        if local_start.hour < 12:
            groups["Morning"].append(slot_data)
        elif local_start.hour < 17:
            groups["Afternoon"].append(slot_data)
        else:
            groups["Evening"].append(slot_data)
    return [(period, items) for period, items in groups.items() if items]


def home_view(request):
    businesses = (
        Business.objects.filter(is_active=True)
        .prefetch_related("resources", "services")
        .order_by("name")
    )
    cards = []
    total_resources = 0
    for biz in businesses:
        active_resources = [r for r in biz.resources.all() if r.is_active]
        active_services = [s for s in biz.services.all() if s.is_active]
        total_resources += len(active_resources)
        min_price = min((s.price_paise for s in active_services), default=0)
        min_duration = min((s.duration_minutes for s in active_services), default=0)
        cards.append(
            {
                "biz": biz,
                "resource_count": len(active_resources),
                "service_count": len(active_services),
                "min_price": f"{min_price / 100:.0f}" if min_price % 100 == 0 else f"{min_price / 100:.2f}",
                "min_duration": min_duration,
                "sample_resources": [r.name for r in active_resources[:3]],
            }
        )
    return render(
        request,
        "booking/home.html",
        {
            "cards": cards,
            "venue_count": len(cards),
            "resource_count": total_resources,
        },
    )


def book_business_view(request, slug):
    business = get_object_or_404(Business, slug=slug, is_active=True)
    resources = list(business.resources.filter(is_active=True).order_by("name"))
    services = list(business.services.filter(is_active=True).order_by("duration_minutes", "name"))
    for svc in services:
        svc.price_display = f"{svc.price_paise / 100:.0f}" if svc.price_paise % 100 == 0 else f"{svc.price_paise / 100:.2f}"

    default_day = date.today() + timedelta(days=1)
    return render(
        request,
        "booking/book.html",
        {
            "business": business,
            "resources": resources,
            "services": services,
            "default_date": default_day.isoformat(),
            "min_date": date.today().isoformat(),
            "quick_dates": _quick_dates(default_day),
        },
    )


def book_slots_partial(request, slug):
    business = get_object_or_404(Business, slug=slug, is_active=True)
    resource_id = request.GET.get("resource")
    service_id = request.GET.get("service")
    day_str = request.GET.get("date")
    fmt = request.GET.get("fmt", "24")

    if not (resource_id and service_id and day_str):
        return render(request, "booking/_slots.html", {"error": "Select a service, resource, and date to check live availability."})

    try:
        selected_day = date.fromisoformat(day_str)
    except ValueError:
        return render(request, "booking/_slots.html", {"error": "Invalid date selected."})

    resource = get_object_or_404(Resource, pk=resource_id, business=business, is_active=True)
    service = get_object_or_404(Service, pk=service_id, business=business, is_active=True)

    tz = ZoneInfo(business.timezone)
    raw_slots = get_slots(resource, service, selected_day)
    grouped = _group_slots(raw_slots, tz, fmt)

    return render(
        request,
        "booking/_slots.html",
        {
            "business": business,
            "resource": resource,
            "service": service,
            "selected_day": selected_day,
            "slot_count": len(raw_slots),
            "grouped_slots": grouped,
            "price_display": f"{service.price_paise / 100:.0f}" if service.price_paise % 100 == 0 else f"{service.price_paise / 100:.2f}",
        },
    )


@login_required
@require_POST
def book_confirm_view(request, slug):
    business = get_object_or_404(Business, slug=slug, is_active=True)
    resource = get_object_or_404(Resource, pk=request.POST.get("resource"), business=business, is_active=True)
    service = get_object_or_404(Service, pk=request.POST.get("service"), business=business, is_active=True)

    try:
        start_at = datetime.fromisoformat(request.POST.get("start_at", ""))
        if start_at.tzinfo is None:
            raise ValueError("Missing timezone offset")
    except ValueError:
        messages.error(request, "Invalid time slot format.")
        return redirect("web-book", slug=business.slug)

    try:
        booking = create_booking(
            customer=request.user,
            resource=resource,
            service=service,
            start_at=start_at,
            idempotency_key=request.POST.get("idempotency_key"),
        )
    except SlotUnavailable:
        messages.error(request, "That slot was just claimed by another user. Please pick another available time.")
        return redirect("web-book", slug=business.slug)
    except BookingError as exc:
        messages.error(request, str(exc))
        return redirect("web-book", slug=business.slug)

    messages.success(
        request,
        f"Confirmed! {booking.service.name} on {booking.resource.name}. Download your .ics calendar invite below.",
    )
    return redirect("web-my-bookings")


@login_required
def my_bookings_view(request):
    status_filter = request.GET.get("status", "all")
    qs = (
        Booking.objects.filter(customer=request.user)
        .select_related("resource__business", "service")
        .order_by("-start_at")
    )
    all_bookings = list(qs)
    confirmed_count = sum(1 for b in all_bookings if b.status == Booking.Status.CONFIRMED)
    cancelled_count = sum(1 for b in all_bookings if b.status == Booking.Status.CANCELLED)

    if status_filter == "confirmed":
        filtered = [b for b in all_bookings if b.status == Booking.Status.CONFIRMED]
    elif status_filter == "cancelled":
        filtered = [b for b in all_bookings if b.status == Booking.Status.CANCELLED]
    else:
        filtered = all_bookings

    items = []
    for b in filtered:
        tz = ZoneInfo(b.resource.business.timezone)
        items.append(
            {
                "obj": b,
                "local_date": b.start_at.astimezone(tz).strftime("%a, %d %b %Y"),
                "local_time": f"{b.start_at.astimezone(tz):%H:%M} – {b.end_at.astimezone(tz):%H:%M}",
                "timezone": b.resource.business.timezone,
                "price_display": f"{b.price_paise / 100:.0f}" if b.price_paise % 100 == 0 else f"{b.price_paise / 100:.2f}",
            }
        )
    return render(
        request,
        "booking/my_bookings.html",
        {
            "items": items,
            "status_filter": status_filter,
            "total_count": len(all_bookings),
            "confirmed_count": confirmed_count,
            "cancelled_count": cancelled_count,
        },
    )


@login_required
def web_reschedule_view(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("resource__business", "service"),
        pk=pk,
        customer=request.user,
    )
    if booking.status != Booking.Status.CONFIRMED:
        messages.error(request, "Only confirmed bookings can be rescheduled.")
        return redirect("web-my-bookings")

    tz = ZoneInfo(booking.resource.business.timezone)
    current_day = booking.start_at.astimezone(tz).date()
    default_day = max(current_day, date.today() + timedelta(days=1))
    return render(
        request,
        "booking/reschedule.html",
        {
            "booking": booking,
            "business": booking.resource.business,
            "current_local": booking.start_at.astimezone(tz).strftime("%a, %d %b %Y at %H:%M"),
            "default_date": default_day.isoformat(),
            "min_date": date.today().isoformat(),
            "quick_dates": _quick_dates(default_day),
        },
    )


@login_required
def web_reschedule_slots_partial(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("resource__business", "service"),
        pk=pk,
        customer=request.user,
    )
    day_str = request.GET.get("date")
    fmt = request.GET.get("fmt", "24")
    try:
        selected_day = date.fromisoformat(day_str or "")
    except ValueError:
        return render(request, "booking/_reschedule_slots.html", {"error": "Invalid date selected."})

    tz = ZoneInfo(booking.resource.business.timezone)
    raw_slots = [
        pair for pair in get_slots(booking.resource, booking.service, selected_day)
        if pair[0] != booking.start_at
    ]
    return render(
        request,
        "booking/_reschedule_slots.html",
        {
            "booking": booking,
            "business": booking.resource.business,
            "selected_day": selected_day,
            "slot_count": len(raw_slots),
            "grouped_slots": _group_slots(raw_slots, tz, fmt),
        },
    )


@login_required
@require_POST
def web_reschedule_confirm_view(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("resource__business", "service"),
        pk=pk,
        customer=request.user,
    )
    try:
        new_start_at = datetime.fromisoformat(request.POST.get("start_at", ""))
        if new_start_at.tzinfo is None:
            raise ValueError("Missing timezone offset")
    except ValueError:
        messages.error(request, "Invalid time slot format.")
        return redirect("web-booking-reschedule", pk=booking.pk)

    try:
        new_booking = reschedule_booking(booking=booking, new_start_at=new_start_at, by_owner=False)
    except SlotUnavailable:
        messages.error(request, "That new slot was just taken. Your original booking is still safely kept.")
        return redirect("web-booking-reschedule", pk=booking.pk)
    except BookingError as exc:
        messages.error(request, str(exc))
        return redirect("web-booking-reschedule", pk=booking.pk)

    tz = ZoneInfo(new_booking.resource.business.timezone)
    messages.success(
        request,
        f"Rescheduled atomically! New time: {new_booking.start_at.astimezone(tz):%a, %d %b %Y at %H:%M}.",
    )
    return redirect("web-my-bookings")


@login_required
@require_POST
def web_cancel_booking_view(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("resource__business"), pk=pk, customer=request.user)
    try:
        cancel_booking(booking=booking, cancelled_by_owner=False)
        messages.success(request, "Booking cancelled and time slot released.")
    except BookingError as exc:
        messages.error(request, str(exc))
    return redirect("web-my-bookings")


@login_required
def web_booking_ics_view(request, pk):
    booking = get_object_or_404(
        Booking.objects.select_related("resource__business", "service"),
        pk=pk,
        customer=request.user,
    )
    response = HttpResponse(build_booking_ics(booking), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="slotwise-booking-{booking.pk}.ics"'
    return response


def login_view(request):
    if request.user.is_authenticated:
        return redirect("web-home")
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        return redirect(request.POST.get("next") or request.GET.get("next") or "web-home")
    return render(
        request,
        "booking/auth.html",
        {"form": form, "mode": "login", "next": request.GET.get("next", "")},
    )


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("web-home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome, {user.username}! Pick a venue below to book a slot.")
        return redirect("web-home")
    return render(request, "booking/auth.html", {"form": form, "mode": "signup"})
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
from .services import BookingError, SlotUnavailable, cancel_booking, create_booking, get_slots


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


def home_view(request):
    businesses = (
        Business.objects.filter(is_active=True)
        .prefetch_related("resources", "services")
        .order_by("name")
    )
    return render(request, "booking/home.html", {"businesses": businesses})


def book_business_view(request, slug):
    business = get_object_or_404(Business, slug=slug, is_active=True)
    resources = list(business.resources.filter(is_active=True).order_by("name"))
    services = list(business.services.filter(is_active=True).order_by("duration_minutes", "name"))
    for svc in services:
        svc.price_display = f"{svc.price_paise / 100:.2f}"

    default_date = (date.today() + timedelta(days=1)).isoformat()
    return render(
        request,
        "booking/book.html",
        {
            "business": business,
            "resources": resources,
            "services": services,
            "default_date": default_date,
        },
    )


def book_slots_partial(request, slug):
    business = get_object_or_404(Business, slug=slug, is_active=True)
    resource_id = request.GET.get("resource")
    service_id = request.GET.get("service")
    day_str = request.GET.get("date")

    if not (resource_id and service_id and day_str):
        return render(request, "booking/_slots.html", {"error": "Select a resource, service, and date."})

    try:
        selected_day = date.fromisoformat(day_str)
    except ValueError:
        return render(request, "booking/_slots.html", {"error": "Invalid date selected."})

    resource = get_object_or_404(Resource, pk=resource_id, business=business, is_active=True)
    service = get_object_or_404(Service, pk=service_id, business=business, is_active=True)

    tz = ZoneInfo(business.timezone)
    raw_slots = get_slots(resource, service, selected_day)
    slots = [
        {
            "label": f"{s.astimezone(tz):%H:%M} – {e.astimezone(tz):%H:%M}",
            "start_iso": s.astimezone(tz).isoformat(),
            "idempotency_key": str(uuid.uuid4()),
        }
        for s, e in raw_slots
    ]

    return render(
        request,
        "booking/_slots.html",
        {
            "business": business,
            "resource": resource,
            "service": service,
            "selected_day": selected_day,
            "slots": slots,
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
        messages.error(request, "That slot was just booked by someone else. Please pick another time.")
        return redirect("web-book", slug=business.slug)
    except BookingError as exc:
        messages.error(request, str(exc))
        return redirect("web-book", slug=business.slug)

    messages.success(
        request,
        f"Confirmed! {booking.service.name} on {booking.resource.name}. You can download the calendar invite below.",
    )
    return redirect("web-my-bookings")


@login_required
def my_bookings_view(request):
    bookings = (
        Booking.objects.filter(customer=request.user)
        .select_related("resource__business", "service")
        .order_by("-start_at")
    )
    items = []
    for b in bookings:
        tz = ZoneInfo(b.resource.business.timezone)
        items.append(
            {
                "obj": b,
                "local_date": b.start_at.astimezone(tz).strftime("%a, %d %b %Y"),
                "local_time": f"{b.start_at.astimezone(tz):%H:%M} – {b.end_at.astimezone(tz):%H:%M}",
                "timezone": b.resource.business.timezone,
                "price_display": f"{b.price_paise / 100:.2f}",
            }
        )
    return render(request, "booking/my_bookings.html", {"items": items})


@login_required
@require_POST
def web_cancel_booking_view(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("resource__business"), pk=pk, customer=request.user)
    try:
        cancel_booking(booking=booking, cancelled_by_owner=False)
        messages.success(request, "Booking cancelled and slot released.")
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
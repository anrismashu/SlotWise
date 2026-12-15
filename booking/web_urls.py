from django.contrib.auth.views import LogoutView
from django.urls import path

from .web_views import (
    book_business_view,
    book_confirm_view,
    book_slots_partial,
    home_view,
    login_view,
    my_bookings_view,
    signup_view,
    web_booking_ics_view,
    web_cancel_booking_view,
    web_reschedule_confirm_view,
    web_reschedule_slots_partial,
    web_reschedule_view,
)

urlpatterns = [
    path("", home_view, name="web-home"),
    path("book/<slug:slug>/", book_business_view, name="web-book"),
    path("book/<slug:slug>/slots/", book_slots_partial, name="web-book-slots"),
    path("book/<slug:slug>/confirm/", book_confirm_view, name="web-book-confirm"),
    path("my-bookings/", my_bookings_view, name="web-my-bookings"),
    path("my-bookings/<int:pk>/reschedule/", web_reschedule_view, name="web-booking-reschedule"),
    path("my-bookings/<int:pk>/reschedule/slots/", web_reschedule_slots_partial, name="web-booking-reschedule-slots"),
    path("my-bookings/<int:pk>/reschedule/confirm/", web_reschedule_confirm_view, name="web-booking-reschedule-confirm"),
    path("my-bookings/<int:pk>/cancel/", web_cancel_booking_view, name="web-booking-cancel"),
    path("my-bookings/<int:pk>/ics/", web_booking_ics_view, name="web-booking-ics"),
    path("login/", login_view, name="web-login"),
    path("signup/", signup_view, name="web-signup"),
    path("logout/", LogoutView.as_view(next_page="web-home"), name="web-logout"),
]
from zoneinfo import ZoneInfo

from django.db import connection
from django.db.models import Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .emails import build_booking_ics
from .models import Booking, Business, Resource, Service
from .serializers import (
    BookingCreateSerializer,
    BookingRescheduleSerializer,
    BookingSerializer,
    BusinessSerializer,
    SlotQuerySerializer,
)
from .services import (
    BookingError,
    SlotUnavailable,
    cancel_booking,
    create_booking,
    get_slots,
    reschedule_booking,
)


class SlotConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "That time slot has just been taken."
    default_code = "slot_conflict"


class HealthCheckView(APIView):
    """Lightweight health probe for Render and uptime monitors."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    @extend_schema(exclude=True)
    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return Response({"status": "ok"})


class BusinessViewSet(viewsets.ReadOnlyModelViewSet):
    """Public: browse businesses with their bookable resources and services."""

    permission_classes = [AllowAny]
    serializer_class = BusinessSerializer
    lookup_field = "slug"
    queryset = Business.objects.filter(is_active=True).order_by("name").prefetch_related(
        Prefetch("resources", queryset=Resource.objects.filter(is_active=True)),
        Prefetch("services", queryset=Service.objects.filter(is_active=True)),
    )


class ResourceSlotsView(APIView):
    """Public: free start times for one resource, one service, one day."""

    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[SlotQuerySerializer],
        responses=inline_serializer(
            "SlotList",
            {
                "date": serializers.DateField(),
                "timezone": serializers.CharField(),
                "slots": inline_serializer(
                    "Slot", {"start_at": serializers.DateTimeField(), "end_at": serializers.DateTimeField()}, many=True
                ),
            },
        ),
    )
    def get(self, request, pk):
        query = SlotQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        resource = get_object_or_404(Resource.objects.select_related("business"), pk=pk, is_active=True)
        service = get_object_or_404(Service, pk=query.validated_data["service"], business_id=resource.business_id, is_active=True)
        tz = ZoneInfo(resource.business.timezone)
        slots = get_slots(resource, service, query.validated_data["date"])
        return Response(
            {
                "date": query.validated_data["date"],
                "timezone": resource.business.timezone,
                "slots": [
                    {"start_at": s.astimezone(tz).isoformat(), "end_at": e.astimezone(tz).isoformat()} for s, e in slots
                ],
            }
        )


class BookingViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    """Customers see their own bookings; business owners also see bookings for their businesses."""

    serializer_class = BookingSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # schema generation has no real user
            return Booking.objects.none()
        user = self.request.user
        return (
            Booking.objects.filter(Q(customer=user) | Q(resource__business__owner=user))
            .select_related("resource__business", "service")
            .distinct()
            .order_by("-start_at")
        )

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description="Optional unique key so retries return the original booking instead of 409.",
            )
        ],
        request=BookingCreateSerializer,
        responses={201: BookingSerializer, 409: OpenApiResponse(description="Slot taken")},
    )
    def create(self, request, *args, **kwargs):
        data = BookingCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            booking = create_booking(
                customer=request.user,
                idempotency_key=request.headers.get("Idempotency-Key"),
                **data.validated_data,
            )
        except SlotUnavailable as exc:
            raise SlotConflict(str(exc))
        except BookingError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=BookingSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        booking = self.get_object()
        is_owner = booking.resource.business.owner_id == request.user.id
        try:
            booking = cancel_booking(booking=booking, cancelled_by_owner=is_owner)
        except BookingError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response(BookingSerializer(booking).data)

    @extend_schema(
        request=BookingRescheduleSerializer,
        responses={201: BookingSerializer, 409: OpenApiResponse(description="New slot taken; original booking kept")},
    )
    @action(detail=True, methods=["post"])
    def reschedule(self, request, pk=None):
        booking = self.get_object()
        data = BookingRescheduleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        is_owner = booking.resource.business.owner_id == request.user.id
        try:
            new_booking = reschedule_booking(
                booking=booking,
                new_start_at=data.validated_data["start_at"],
                by_owner=is_owner,
            )
        except SlotUnavailable as exc:
            raise SlotConflict(str(exc))
        except BookingError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response(BookingSerializer(new_booking).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={200: OpenApiResponse(description="RFC 5545 .ics calendar file")})
    @action(detail=True, methods=["get"])
    def ics(self, request, pk=None):
        booking = self.get_object()
        response = HttpResponse(build_booking_ics(booking), content_type="text/calendar; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="slotwise-booking-{booking.pk}.ics"'
        return response
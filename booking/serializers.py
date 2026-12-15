from rest_framework import serializers

from .models import Booking, Business, Resource, Service


class ResourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resource
        fields = ["id", "name"]


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = ["id", "name", "duration_minutes", "price_paise"]


class BusinessSerializer(serializers.ModelSerializer):
    resources = ResourceSerializer(many=True, read_only=True)
    services = ServiceSerializer(many=True, read_only=True)

    class Meta:
        model = Business
        fields = ["id", "name", "slug", "timezone", "cancellation_hours", "resources", "services"]


class BookingSerializer(serializers.ModelSerializer):
    resource_name = serializers.CharField(source="resource.name", read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)
    business = serializers.CharField(source="resource.business.name", read_only=True)

    class Meta:
        model = Booking
        fields = [
            "id", "business", "resource", "resource_name", "service", "service_name",
            "start_at", "end_at", "status", "price_paise", "created_at", "cancelled_at",
        ]
        read_only_fields = fields


class BookingCreateSerializer(serializers.Serializer):
    resource = serializers.PrimaryKeyRelatedField(queryset=Resource.objects.filter(is_active=True))
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.filter(is_active=True))
    start_at = serializers.DateTimeField(help_text="ISO 8601 with offset, e.g. 2026-12-21T18:00:00+05:30")


class SlotQuerySerializer(serializers.Serializer):
    service = serializers.IntegerField(help_text="Service id")
    date = serializers.DateField(help_text="Local date at the business, YYYY-MM-DD")


class BookingRescheduleSerializer(serializers.Serializer):
    start_at = serializers.DateTimeField(help_text="New ISO 8601 start time with offset")
from django.contrib import admin

from .models import AvailabilityException, AvailabilityRule, Booking, Business, Resource, Service


class OwnerScopedAdmin(admin.ModelAdmin):
    """Business owners (staff users) only see and edit their own data; superusers see everything."""

    owner_lookup = "owner"  # path from this model to the owning user
    scoped_fks = {}  # {"field_name": "path_to_owner_on_the_related_model"}

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(**{self.owner_lookup: request.user})

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser and db_field.name in self.scoped_fks:
            related = db_field.remote_field.model
            kwargs["queryset"] = related._default_manager.filter(**{self.scoped_fks[db_field.name]: request.user})
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Business)
class BusinessAdmin(OwnerScopedAdmin):
    list_display = ["name", "slug", "timezone", "is_active"]
    prepopulated_fields = {"slug": ("name",)}

    def get_exclude(self, request, obj=None):
        return None if request.user.is_superuser else ("owner",)

    def save_model(self, request, obj, form, change):
        if not change and not request.user.is_superuser:
            obj.owner = request.user
        super().save_model(request, obj, form, change)


@admin.register(Resource)
class ResourceAdmin(OwnerScopedAdmin):
    owner_lookup = "business__owner"
    scoped_fks = {"business": "owner"}
    list_display = ["name", "business", "is_active"]


@admin.register(Service)
class ServiceAdmin(OwnerScopedAdmin):
    owner_lookup = "business__owner"
    scoped_fks = {"business": "owner"}
    list_display = ["name", "business", "duration_minutes", "price_paise", "is_active"]


@admin.register(AvailabilityRule)
class AvailabilityRuleAdmin(OwnerScopedAdmin):
    owner_lookup = "resource__business__owner"
    scoped_fks = {"resource": "business__owner"}
    list_display = ["resource", "weekday", "start_time", "end_time"]


@admin.register(AvailabilityException)
class AvailabilityExceptionAdmin(OwnerScopedAdmin):
    owner_lookup = "resource__business__owner"
    scoped_fks = {"resource": "business__owner"}
    list_display = ["resource", "date", "reason"]


@admin.register(Booking)
class BookingAdmin(OwnerScopedAdmin):
    """Owners can view bookings and mark them completed/no-show. Creating goes through the API only."""

    owner_lookup = "resource__business__owner"
    list_display = ["start_at", "resource", "service", "customer", "status"]
    list_filter = ["status", "resource"]
    readonly_fields = ["resource", "service", "customer", "start_at", "end_at", "price_paise", "created_at", "cancelled_at"]

    def has_add_permission(self, request):
        return False

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BookingViewSet, BusinessViewSet, ResourceSlotsView

router = DefaultRouter()
router.register("businesses", BusinessViewSet, basename="business")
router.register("bookings", BookingViewSet, basename="booking")

urlpatterns = [
    path("resources/<int:pk>/slots/", ResourceSlotsView.as_view(), name="resource-slots"),
    path("", include(router.urls)),
]

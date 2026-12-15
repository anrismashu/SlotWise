from rest_framework import generics
from rest_framework.permissions import AllowAny

from .serializers import RegisterSerializer


class RegisterView(generics.CreateAPIView):
    """Create a customer account. Then POST /api/auth/token/ to get an API token."""

    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]

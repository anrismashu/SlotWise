from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user model from day one: painful to add later, free to add now."""

    phone = models.CharField(max_length=20, blank=True)

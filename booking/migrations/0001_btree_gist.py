from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations


class Migration(migrations.Migration):
    """Needed so an exclusion constraint can mix '=' on resource_id with '&&' on a time range."""

    dependencies = []
    operations = [BtreeGistExtension()]

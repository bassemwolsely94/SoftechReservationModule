"""Merge the two parallel bi 0005 migrations (Task 4 `unclassified` line, Task 6 nullable note difference)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('bi', '0005_reconnote_difference_nullable'),
        ('bi', '0005_unclassified_line'),
    ]

    operations = []

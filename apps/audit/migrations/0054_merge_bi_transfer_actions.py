"""Merge BI's audit actions (0049-0053) with the transfer actions merged to main (0049-0051)."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('audit', '0053_bi_actions_combined'),
        ('audit', '0051_transfer_cancelled_action'),
    ]

    operations = []

"""softech_parity_recheck — recheck parity cases that are still 'unchecked' plus the cases first
checked yesterday (Cairo date), once each. Read-only on SOFTECH."""
import datetime as dt
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.softech_parallel import parity
from apps.softech_parallel.models import ParityCase

CAIRO = ZoneInfo('Africa/Cairo')


def due_cases():
    today = timezone.now().astimezone(CAIRO).date()
    start = dt.datetime.combine(today - dt.timedelta(days=1), dt.time.min, tzinfo=CAIRO)
    end = dt.datetime.combine(today, dt.time.min, tzinfo=CAIRO)
    return list(ParityCase.objects.filter(
        Q(status='unchecked') | Q(first_checked_at__gte=start, first_checked_at__lt=end)
    ).select_related('branch').order_by('pk'))


def run():
    cases = due_cases()
    for c in cases:
        parity.check_document(c.workflow, c.branch.softech_branch_id, c.doc_key, c.stamp)
    return len(cases)


class Command(BaseCommand):
    help = 'Recheck unchecked parity cases and those first checked yesterday.'

    def handle(self, *a, **kw):
        self.stdout.write(f'rechecked {run()} parity case(s)')

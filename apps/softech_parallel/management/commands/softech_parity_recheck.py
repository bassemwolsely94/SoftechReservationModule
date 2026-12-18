"""softech_parity_recheck — recheck parity cases that are still 'unchecked' plus the cases first
checked yesterday (Cairo date), once each. Read-only on SOFTECH."""
import datetime as dt
import logging
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from apps.softech_parallel import parity
from apps.softech_parallel.models import ParityCase

logger = logging.getLogger(__name__)
CAIRO = ZoneInfo('Africa/Cairo')


def due_cases():
    today = timezone.now().astimezone(CAIRO).date()
    start = dt.datetime.combine(today - dt.timedelta(days=1), dt.time.min, tzinfo=CAIRO)
    end = dt.datetime.combine(today, dt.time.min, tzinfo=CAIRO)
    return list(ParityCase.objects.filter(
        Q(status='unchecked') | Q(first_checked_at__gte=start, first_checked_at__lt=end)
    ).select_related('branch').order_by('pk'))


def run():
    """Recheck every due case once; one failing case never stops the batch. Returns counts."""
    counts = {'ok': 0, 'different': 0, 'unchecked': 0, 'failed': 0}
    for c in due_cases():
        try:
            r = parity.check_document(c.workflow, c.branch.softech_branch_id, c.doc_key, c.stamp)
            counts[r.status] += 1
        except Exception as exc:
            counts['failed'] += 1
            logger.error('[softech_parity] recheck of case %s (%s, branch %s) failed: %s',
                         c.pk, c.workflow, c.branch.softech_branch_id, type(exc).__name__)
    return counts


class Command(BaseCommand):
    help = 'Recheck unchecked parity cases and those first checked yesterday.'

    def handle(self, *a, **kw):
        c = run()
        self.stdout.write('rechecked %d parity case(s): ok=%d different=%d unchecked=%d failed=%d'
                          % (sum(c.values()), c['ok'], c['different'], c['unchecked'], c['failed']))

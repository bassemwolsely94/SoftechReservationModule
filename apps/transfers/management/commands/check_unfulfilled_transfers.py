"""
apps/transfers/management/commands/check_unfulfilled_transfers.py

Run daily via Windows Task Scheduler (ElRezeiky_Transfer_Flag_Check, 17:00):
  python manage.py check_unfulfilled_transfers
  python manage.py check_unfulfilled_transfers --dry-run

Flags completed transfers whose items have not sold at the requesting branch since
the transfer completed. A transfer is looked at once it is --days old (default 14)
and for --window more days (default 30), so the first run after a gap does not flag
the whole history. Each transfer is flagged at most once: the notification's
dedup key is permanent (dedup_once), so a daily run never repeats it.

Read-only apart from the notifications it sends; never touches SOFTECH.
Rebuilt 2026-12-17 for the multi-item TransferRequest (the 2026-04 version used
fields that no longer exist and crashed on every run).
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

SALE_DOC = '115'


def unsold_lines(transfer):
    """The transfer's received lines with no sale of that item at the requesting
    branch since the transfer completed."""
    from apps.customers.models import PurchaseHistoryLine

    lines = [ln for ln in transfer.items.all()
             if ln.item_id and (ln.received_quantity
                                if ln.received_quantity is not None
                                else ln.effective_qty) > 0]
    if not lines:
        return []
    sold = set(
        PurchaseHistoryLine.objects.filter(
            purchase__branch_id=transfer.requesting_branch_id,
            purchase__doc_code=SALE_DOC,
            purchase__invoice_date__gte=transfer.completed_at,
            item_id__in=[ln.item_id for ln in lines],
        ).values_list('item_id', flat=True).distinct()
    )
    return [ln for ln in lines if ln.item_id not in sold]


class Command(BaseCommand):
    help = 'Flag completed transfers whose items have not sold at the requesting branch'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=14,
                            help='Days after completion before a transfer is checked (default 14)')
        parser.add_argument('--window', type=int, default=30,
                            help='Days a transfer stays eligible after --days (default 30)')
        parser.add_argument('--dry-run', action='store_true',
                            help='List what would be flagged; send nothing')

    def handle(self, *args, **options):
        from apps.transfers.models import TransferRequest
        from apps.transfers.notifications import notify_unfulfilled_flag

        now = timezone.now()
        newest = now - timedelta(days=options['days'])
        oldest = newest - timedelta(days=options['window'])
        candidates = (
            TransferRequest.objects
            .filter(status='completed', completed_at__lte=newest, completed_at__gt=oldest)
            .select_related('requesting_branch')
            .prefetch_related('items__item')
            .order_by('completed_at')
        )

        flagged = 0
        for transfer in candidates:
            unsold = unsold_lines(transfer)
            if not unsold:
                continue
            flagged += 1
            names = ', '.join(ln.item.name for ln in unsold[:5])
            self.stdout.write(f'  Transfer #{transfer.id} @ {transfer.requesting_branch}: '
                              f'{len(unsold)} item(s) unsold - {names}')
            if not options['dry_run']:
                notify_unfulfilled_flag(transfer, unsold)

        mode = 'would be flagged (dry run)' if options['dry_run'] else 'flagged'
        self.stdout.write(self.style.SUCCESS(f'Check complete - {flagged} transfers {mode}'))

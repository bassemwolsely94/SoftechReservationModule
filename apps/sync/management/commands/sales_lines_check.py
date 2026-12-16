"""
sales_lines_check — do mirrored sale lines (customers_purchasehistoryline) add up to their invoice headers?

Local PostgreSQL only; never touches SOFTECH.

    python manage.py sales_lines_check --start 2026-01 --end 2026-12          # report per month / branch
    python manage.py sales_lines_check --start 2026-10 --end 2026-10 --repair  # dry run: what would be removed
    python manage.py sales_lines_check --start 2026-10 --end 2026-10 --repair --apply

--repair removes ONLY the provable second copy of lines written twice by two overlapping sync runs
(9 Oct 2026: every document of 1–7 Oct 2026). Any other mismatch is listed and left alone — re-sync those
days from SOFTECH (backfill_sales_history). The removal is one transaction and one AuditLog row.
"""
import datetime as _dt

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.sync import sales_line_integrity as sli


def _month(s, end=False):
    try:
        y, m = (int(x) for x in s.split('-'))
        d = _dt.date(y, m, 1)
    except (ValueError, AttributeError):
        raise CommandError(f'month must be YYYY-MM, got {s!r}')
    if end:
        d = _dt.date(y + (m == 12), m % 12 + 1, 1)
    return timezone.make_aware(_dt.datetime.combine(d, _dt.time()))


class Command(BaseCommand):
    help = 'Check that mirrored sale lines add up to their invoice headers; optionally remove provable duplicates.'

    def add_arguments(self, parser):
        parser.add_argument('--start', required=True, help='first month YYYY-MM')
        parser.add_argument('--end', required=True, help='last month YYYY-MM (inclusive)')
        parser.add_argument('--repair', action='store_true', help='plan the removal of provable duplicate lines')
        parser.add_argument('--apply', action='store_true', help='with --repair: actually delete them')

    def handle(self, *args, **o):
        if o['apply'] and not o['repair']:
            raise CommandError('--apply only works with --repair')
        start, end = _month(o['start']), _month(o['end'], end=True)
        rows = sli.header_mismatches(start, end)
        if not rows:
            self.stdout.write(self.style.SUCCESS('All sale lines add up to their invoice headers.'))
            return
        self.stdout.write('Month    Branch  Documents  Lines − header')
        for (month, branch), (n, diff) in sli.summarise(rows).items():
            self.stdout.write(f'{month}  {branch!s:>6}  {n:>9}  {diff:>14,.2f}')
        if not o['repair']:
            return

        delete_ids, provable, unprovable = sli.plan_duplicate_repair(start, end)
        self.stdout.write(f'\nProvable duplicates: {len(provable)} documents, {len(delete_ids)} lines to remove.')
        if unprovable:
            self.stdout.write(self.style.WARNING(
                f'{len(unprovable)} documents do not match the doubled pattern — not touched; '
                f're-sync those days with backfill_sales_history. First ones: '
                + ', '.join(r['softech_invoice_id'] for r in unprovable[:10])))
        if not o['apply']:
            self.stdout.write('Dry run — nothing deleted. Add --apply to remove them.')
            return
        if not delete_ids:
            return

        from apps.audit.models import AuditLog
        from apps.customers.models import PurchaseHistoryLine
        with transaction.atomic():
            removed, _ = PurchaseHistoryLine.objects.filter(id__in=delete_ids).delete()
            AuditLog.objects.create(
                action='sales_lines_duplicates_removed', model_name='customers.PurchaseHistoryLine',
                object_id=f'{o["start"]}..{o["end"]}', object_repr=f'{removed} duplicate sale lines',
                user_name='manage.py sales_lines_check',
                new_data={'documents': len(provable), 'lines_removed': removed,
                          'first_invoices': [r['softech_invoice_id'] for r in provable[:20]]},
                note='Second copy of lines written twice by overlapping sync runs (local mirror only; SOFTECH untouched)')
        left = sli.header_mismatches(start, end)
        self.stdout.write(self.style.SUCCESS(
            f'Removed {removed} duplicate lines from {len(provable)} documents. Mismatches left: {len(left)}.'))

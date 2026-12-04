"""manage.py bi_backfill --from 2020-01 --to 2025-12 [--max-months 1] [--force-hours]

Night back-fill of monthly finance snapshots from SOFTECH (read-only, via FinanceSyncEngine).
Refuses outside SystemSetting `bi_backfill_window` (default 01:00-06:00, Cairo local) unless
--force-hours. Processes up to --max-months pending months on one SOFTECH connection; resumable."""
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.bi import backfill
from config.sybase import get_sybase_connection


def _ym(value: str) -> date:
    try:
        y, m = value.split('-')
        return date(int(y), int(m), 1)
    except (ValueError, TypeError):
        raise CommandError(f'expected YYYY-MM, got "{value}"')


class Command(BaseCommand):
    help = 'Back-fill monthly finance snapshots from SOFTECH (night window, resumable)'

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='start', required=True, help='first month, YYYY-MM')
        parser.add_argument('--to', dest='end', required=True, help='last month, YYYY-MM')
        parser.add_argument('--max-months', type=int, default=1)
        parser.add_argument('--force-hours', action='store_true',
                            help='run outside the bi_backfill_window night window')

    def handle(self, *args, **o):
        start, end = _ym(o['start']), _ym(o['end'])
        if start > end:
            raise CommandError('--from is after --to')
        if o['max_months'] < 1:
            raise CommandError('--max-months must be at least 1')
        if not o['force_hours'] and not backfill.in_window():
            raise CommandError(f'outside the back-fill window ({backfill.WINDOW_KEY}); '
                               f'use --force-hours to run anyway')

        todo = backfill.next_pending(start, end)[:o['max_months']]
        if not todo:
            self.stdout.write('nothing pending')
            return
        conn = get_sybase_connection()
        try:
            for y, m in todo:
                bm = backfill.run_month(y, m, conn=conn)
                self.stdout.write(f'{y}-{m:02d}: {bm.status} rows={bm.rows}'
                                  + (f' — {bm.error}' if bm.error else ''))
        finally:
            try:
                conn.close()
            except Exception:
                pass

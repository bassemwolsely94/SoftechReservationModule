"""Owner BI — night back-fill of monthly finance snapshots from SOFTECH (read-only).

Reuses the existing FinanceSyncEngine (snapshots + expenses only); adds no SOFTECH SQL and writes
nothing to SOFTECH. Progress is one BackfillMonth row per month, so a run can stop at any point and
the next night picks up the months that are not done / no_source. Re-running a month is idempotent
(the engine upserts)."""
from __future__ import annotations

import logging
from datetime import date, time

from django.utils import timezone

from apps.bi.models import BackfillMonth
from apps.config.services import get_setting
from apps.finance.engine.sync_engine import FinanceSyncEngine
from core.errors import public_error

logger = logging.getLogger('bi.backfill')

WINDOW_KEY = 'bi_backfill_window'
DEFAULT_WINDOW = '01:00-06:00'


EXPENSES_NOT_LOADED = 'expenses did not load'


def run_month(year: int, month: int, *, conn=None) -> BackfillMonth:
    """Back-fill one month. A month whose expenses did not load is `failed` (not `done`), so
    next_pending retries it. Writes one AuditLog row (system actor) per call."""
    from apps.audit.models import AuditLog

    bm, _ = BackfillMonth.objects.get_or_create(year=year, month=month)
    engine = FinanceSyncEngine(
        year, month, skip_coa=True, skip_journal=True, skip_inventory=True, skip_treasury=True,
        skip_expenses=False, create_missing_branches=True, sybase_conn=conn,
    )
    try:
        engine.run()
    except Exception as exc:
        bm.status, bm.rows = 'failed', 0
        bm.error = public_error(None, exc)
    else:
        bm.rows = engine.branch_snapshots_written
        if not engine.expenses_ok:
            bm.status, bm.error = 'failed', EXPENSES_NOT_LOADED
        else:
            bm.status = 'done' if engine.snapshot_source_rows else 'no_source'
            bm.error = ''
    # Read even on failure (step 2 commits on its own), keeping only branches that survived a rollback.
    created_codes = list(engine.created_branch_codes)
    if created_codes and bm.status == 'failed':
        from apps.branches.models import Branch
        kept = set(Branch.objects.filter(softech_branch_id__in=created_codes)
                   .values_list('softech_branch_id', flat=True))
        created_codes = [c for c in created_codes if c in kept]
    if created_codes:
        logger.warning('bi backfill %s-%02d created closed branches %s', year, month, created_codes)
    bm.ran_at = timezone.now()
    bm.save(update_fields=['status', 'rows', 'error', 'ran_at'])
    AuditLog.log('bi_backfill_month', obj=bm, note=f'{year}-{month:02d} {bm.status}',
                 extra={'year': year, 'month': month, 'status': bm.status, 'rows': bm.rows,
                        'created_branches': created_codes, 'error': bm.error})
    return bm


def _months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def next_pending(start: date, end: date) -> list[tuple[int, int]]:
    finished = set(BackfillMonth.objects.filter(status__in=['done', 'no_source'])
                   .values_list('year', 'month'))
    return [ym for ym in _months(start, end) if ym not in finished]


def _parse_window(raw: str) -> tuple[time, time]:
    a, b = raw.strip().split('-')
    return time.fromisoformat(a.strip()), time.fromisoformat(b.strip())


def in_window(now=None) -> bool:
    """True when Cairo-local `now` is inside SystemSetting bi_backfill_window ("HH:MM-HH:MM",
    end exclusive; a window may cross midnight). A malformed setting falls back to the default."""
    now = now or timezone.localtime()
    try:
        start, end = _parse_window(get_setting(WINDOW_KEY, default=DEFAULT_WINDOW) or DEFAULT_WINDOW)
    except ValueError:
        start, end = _parse_window(DEFAULT_WINDOW)
    t = timezone.localtime(now).time() if timezone.is_aware(now) else now.time()
    if start <= end:
        return start <= t < end
    return t >= start or t < end

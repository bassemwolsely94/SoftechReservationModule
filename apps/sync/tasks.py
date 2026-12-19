"""
apps/sync/tasks.py
Sync engine: reads from Sybase ASE 12.5 → writes to PostgreSQL.
Runs every 5 minutes via APScheduler.
ABSOLUTE RULE: NEVER INSERT/UPDATE/DELETE on any Sybase connection.

Performance strategy (per-table):
  • Pre-load all lookup dicts (item_map, branch_map, etc.) ONCE before the loop
    instead of issuing a SELECT per row (eliminates N+1 queries entirely).
  • Use bulk_create(update_conflicts=True) which PostgreSQL executes as a single
    batched INSERT … ON CONFLICT (unique_key) DO UPDATE — one round-trip per
    batch of 500–1000 rows instead of one round-trip per row.
  Expected speedup: ~20–30× (sync_stock alone drops from ~390,000 queries to ~130).
"""
import datetime as _dt
from decimal import Decimal
import logging
import time
from collections import defaultdict

from apscheduler.schedulers.background import BackgroundScheduler
from django.utils import timezone

from config.sybase import SoftechAccessDenied, SoftechReadOnlyError, get_sybase_connection
from config.writers import writer_allowed
from apps.sync.sybase_queries import (
    QUERY_BRANCHES, QUERY_CATEGORIES, QUERY_ITEMS, QUERY_STOCK,
    QUERY_CUSTOMERS, QUERY_CUSTOMER_PHONES,
    QUERY_PERSONTYPES, QUERY_PERSONTYPESCLASSIF,
    QUERY_CUSTOMER_SALES_LINES_RECENT, QUERY_CUSTOMER_SALES_LINES_FULL,
    QUERY_USERS,
    QUERY_ITEMSPRODUCERS, QUERY_ITEMSUNITS, QUERY_ITEMSHAPE,
    QUERY_ITEMSORIGIN, QUERY_ITEMSEFFECT, QUERY_ITEMSEFFECT2,
    QUERY_ACTIVE_INGREDIENTS, QUERY_ITEMSAI,
    QUERY_CUSTDISCPCLASSIF,
    QUERY_ITEM_BARCODES,
)
from apps.catalog.models import Item, Category, ItemStock, ItemBarcode
from apps.catalog.search_index import build_search_name
from apps.customers.models import Customer, PurchaseHistory, PurchaseHistoryLine
from apps.branches.models import Branch
from apps.sync.models import SyncRun, SyncLog
from apps.reservations.signals import check_stock_for_pending_reservations

logger = logging.getLogger('elrezeiky.sync')


# ── helpers ───────────────────────────────────────────────────────────────────

# jConnect / socket messages that mean "the session is gone", not "the data is bad".
_CONNECTION_ERROR_MARKERS = (
    'jz0c0', 'jz006', 'jz0t3', 'connection is already closed', 'connection reset',
    'connection refused', 'broken pipe', 'socket closed', 'timed out', 'timeout',
)


def _is_connection_error(exc):
    # N4: a gate/read-only refusal is not a dropped session - never reconnect-and-retry it.
    if isinstance(exc, (SoftechAccessDenied, SoftechReadOnlyError)):
        return False
    msg = str(exc).lower()
    return any(m in msg for m in _CONNECTION_ERROR_MARKERS)


class _LaneConnection:
    """One SOFTECH connection for a sync lane, with ONE reconnect-and-retry per run
    (P-56 §3; same rule as the transit receipt fix). A step that hits a dropped
    session is re-run from the start on a fresh connection; a second failure fails
    the lane. Steps only write after their full SELECT has been read, so a failed
    read never leaves partial "zero" values behind. Other errors are not retried."""

    def __init__(self):
        self.retried = False
        try:
            self.conn = get_sybase_connection(isolation0=True)
        except Exception as exc:
            if not _is_connection_error(exc):
                raise
            self.retried = True
            logger.warning('[sync] SOFTECH connect failed (%s) — retrying once', exc)
            self.conn = get_sybase_connection(isolation0=True)

    def run(self, step, *args, **kwargs):
        try:
            return step(self.conn, *args, **kwargs)
        except Exception as exc:
            if self.retried or not _is_connection_error(exc):
                raise
            self.retried = True
            logger.warning('[sync] %s lost the SOFTECH connection (%s) — reconnecting once',
                           getattr(step, '__name__', 'step'), exc)
            self.close()
            self.conn = get_sybase_connection(isolation0=True)
            return step(self.conn, *args, **kwargs)

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


def _to_decimal(val):
    try:
        return Decimal(str(val)) if val is not None else Decimal('0')
    except Exception:
        return Decimal('0')


_STOCK_QTY_STEP = Decimal('0.001')   # ItemStock quantity columns: decimal_places=3


def _to_stock_qty(val):
    """A SOFTECH stock quantity rounded the way it is stored (3 decimals, half-up), so comparing it with
    the stored value is like for like. SOFTECH keeps strip quantities with up to 5 decimals; compared raw,
    ~2,785 rows looked changed on every 5-minute run (doc 40 §10.1). Column precision itself = S10."""
    from decimal import ROUND_HALF_UP
    return _to_decimal(val).quantize(_STOCK_QTY_STEP, rounding=ROUND_HALF_UP)


def _to_date(val):
    if val is None:
        return None
    if isinstance(val, _dt.datetime):
        return val.date()
    if isinstance(val, _dt.date):
        return val
    return None


def _aware(dt):
    """
    Make a naive SOFTECH datetime timezone-aware in the project default zone
    (Africa/Cairo). SOFTECH stores wall-clock Cairo local time; saving it naive
    under USE_TZ=True triggers a RuntimeWarning and — if a non-Cairo timezone is
    ever active on the thread — would misinterpret the value. Localising to the
    DEFAULT zone (never the per-thread current zone) makes storage correct and
    stable regardless of request context. None / already-aware values pass through.
    """
    if not isinstance(dt, _dt.datetime):
        return None
    if timezone.is_aware(dt):
        return dt
    return timezone.make_aware(dt, timezone.get_default_timezone())


# ── main entry point ──────────────────────────────────────────────────────────

def run_full_sync(full_history=False, manual=False):
    """
    Main sync entry point (manual trigger / initial backfill).
    Pass full_history=True for the initial backfill (90 days of sales).
    """
    sync_run = SyncRun.objects.create(status='running', lane='full', manual=manual)
    total = 0
    lc = None
    try:
        lc = _LaneConnection()

        total += lc.run(sync_branches, sync_run)
        total += lc.run(sync_categories, sync_run)
        total += lc.run(sync_items, sync_run)
        total += lc.run(sync_item_barcodes, sync_run)
        total += lc.run(sync_stock, sync_run, full=True)   # the full lane always reads in full (doc 40 §3.2)
        total += lc.run(sync_customers, sync_run, full=True)
        total += lc.run(sync_sales, sync_run, full_history=full_history)
        total += lc.run(sync_users, sync_run)
        total += lc.run(_maybe_sync_permissions, sync_run)

        lc.close()
        lc = None   # closed cleanly; the finally has nothing to do

        sync_run.status = 'success'
        sync_run.records_synced = total
        sync_run.completed_at = timezone.now()
        sync_run.save()

        # run_full_sync touches BOTH master data and fast-changing data, so it
        # fires both hook sets (same helpers the tiered lanes use).
        _run_master_hooks()
        _run_reactive_hooks()

        logger.info(f"Sync complete — {total} records synced in "
                    f"{(timezone.now() - sync_run.started_at).seconds}s")

    except Exception as e:
        sync_run.status = 'failed'
        sync_run.error_message = str(e)
        sync_run.completed_at = timezone.now()
        sync_run.save()
        logger.error(f"Sync failed: {e}", exc_info=True)
    finally:
        # Fix 1: a failed/timed-out run must still close the connection — otherwise
        # it (and its still-running query) hangs on SOFTECH until the server notices.
        if lc is not None:
            lc.close()

    return sync_run


# ── Tiered sync lanes ─────────────────────────────────────────────────────────
# run_full_sync (above) pulls EVERYTHING and is used for the manual trigger and
# the initial backfill. For the scheduled cadence we split the work into two
# lanes so the expensive full snapshots (items ~40s, customers ~100s) don't run
# on every tick:
#   • run_fast_sync — stock + sales, every SYNC_FAST_MINUTES (default 5)
#   • run_slow_sync — items/customers/etc, every SYNC_SLOW_MINUTES (default 60)
# The lanes share the exact same sync_* step functions and post-hook helpers as
# run_full_sync, so there is no behavioural divergence — only scheduling.
#
# Eventual consistency note: sync_sales(RECENT) re-pulls today+yesterday every
# run. A sale whose PIC customer isn't imported yet lands on the account's
# placeholder customer and is re-linked to the person on a later tick (or by the
# 03:45 7-day sales_history_catchup) once the slow lane imports them.

def _maybe_sync_permissions(conn, sync_run):
    """
    ERP permission mirror — picks up new SOFTECH permission grants. Permissions
    change rarely, so refresh at most hourly to avoid a 5.5k-row upsert on every
    tick. Never breaks the caller if it fails. Returns rows synced (0 if skipped).
    """
    try:
        from apps.users.models import ErpGroupPermission
        from datetime import timedelta
        last = ErpGroupPermission.objects.order_by('-synced_at').values_list('synced_at', flat=True).first()
        if last is None or (timezone.now() - last) >= timedelta(minutes=60):
            n = sync_erp_permissions(conn, sync_run)
            # Re-derive platform module permissions (SOFTECH authoritative)
            try:
                from apps.users.erp_permissions import seed_system_map, derive_group_permissions
                seed_system_map()           # no-op once seeded
                derive_group_permissions()
            except Exception as der_err:
                logger.warning(f"ERP permission derivation skipped: {der_err}")
            return n
    except Exception as perm_err:
        logger.warning(f"ERP permission sync skipped: {perm_err}")
    return 0


def _run_reactive_hooks():
    """
    Post-sync hooks that react to fast-changing STOCK/SALES data. Run after every
    fast (and full) sync. Each is independently guarded — one failing never breaks
    the others or the sync.
    """
    check_stock_for_pending_reservations()

    # Fire stock-available notifications
    try:
        from django.core import management
        management.call_command('notify_stock_available', verbosity=0)
    except Exception as notif_err:
        logger.warning(f"Stock notification hook failed: {notif_err}")

    # Back-in-stock recovery: flag demand lines whose wanted item is now in stock.
    try:
        from apps.demand.service import detect_restocked_demand
        flagged = detect_restocked_demand()
        if flagged:
            logger.info(f"Demand recovery: {flagged} line(s) flagged back-in-stock")
    except Exception as rec_err:
        logger.warning(f"Demand recovery sweep failed (non-fatal): {rec_err}")


def _run_master_hooks():
    """
    Post-sync hooks tied to MASTER data (customers/items/finance). Run after every
    slow (and full) sync. Each is independently guarded.
    """
    # Invalidate the analytics channel-label cache so fresh ptclassifcode labels
    # from persontypesclassif are reflected immediately.
    try:
        import apps.analytics.views as _av
        _av._channel_label_cache = None
        _av._person_type_label_cache = None
    except Exception:
        pass

    # Current-month finance snapshots (snapshot-only, no journal scan).
    try:
        _sync_finance_snapshots()
    except Exception as fin_err:
        logger.warning(f"Finance snapshot post-sync failed (non-fatal): {fin_err}")

    # Poll pending ERP match verifications.
    try:
        _poll_erp_matches()
    except Exception as erp_err:
        logger.warning(f"ERP match polling failed (non-fatal): {erp_err}")

    # Sync SOFTECH PIC points balances into LoyaltyAccount.softech_points_balance.
    # (_award_loyalty_points_for_recent_purchases is DISABLED — SOFTECH awards
    # purchase points natively; awarding here would double-count.)
    try:
        _sync_softech_points_balances()
    except Exception as loyalty_err:
        logger.warning('softech_points_sync failed (non-fatal): %s', loyalty_err)


def run_fast_sync(manual=False):
    """
    FAST lane (default every 5 min): fast-changing data only — stock + sales —
    plus the reactive stock hooks. branches is included because it's instant and
    keeps branch_map fresh so new-branch stock/sales rows resolve their FK.
    """
    sync_run = SyncRun.objects.create(status='running', lane='fast', manual=manual)
    total = 0
    lc = None

    def _p(step, phase, message):
        # live progress for the on-screen bar (same shape as the items lane)
        sync_run.progress = {'phase': phase, 'message': message, 'step': step, 'steps': 4}
        sync_run.save(update_fields=['progress'])

    try:
        _p(0, 'connect', 'الاتصال بسيرفر SOFTECH…')
        lc = _LaneConnection()
        _p(1, 'branches', 'تحديث الفروع…')
        total += lc.run(sync_branches, sync_run)
        _p(2, 'stock', 'سحب أرصدة الفروع (stkbal)…')
        total += lc.run(sync_stock, sync_run)
        _p(3, 'sales', 'سحب حركات البيع (stktrans)…')
        total += lc.run(sync_sales, sync_run, full_history=False)
        lc.close()
        lc = None
        sync_run.progress = {'phase': 'done', 'message': 'اكتملت مزامنة الأرصدة والمبيعات', 'step': 4, 'steps': 4}

        sync_run.status = 'success'
        sync_run.records_synced = total
        sync_run.completed_at = timezone.now()
        sync_run.save()

        _run_reactive_hooks()
        logger.info(f"Fast sync complete — {total} records in "
                    f"{(timezone.now() - sync_run.started_at).seconds}s")
    except Exception as e:
        sync_run.status = 'failed'
        sync_run.error_message = str(e)
        sync_run.completed_at = timezone.now()
        sync_run.save()
        logger.error(f"Fast sync failed: {e}", exc_info=True)
    finally:
        if lc is not None:   # Fix 1: never leak a timed-out connection on SOFTECH
            lc.close()
    return sync_run


def run_slow_sync(manual=False):
    """
    SLOW lane (default every 60 min): expensive, slow-changing master data —
    categories, items, barcodes, customers, users, permissions — plus the master
    post-hooks. This carries the heavy full-snapshot cost that used to run on
    every tick.
    """
    sync_run = SyncRun.objects.create(status='running', lane='slow', manual=manual)
    total = 0
    lc = None
    try:
        lc = _LaneConnection()
        total += lc.run(sync_categories, sync_run)
        total += lc.run(sync_items, sync_run)
        total += lc.run(sync_item_barcodes, sync_run)
        total += lc.run(sync_customers, sync_run)
        total += lc.run(sync_users, sync_run)
        total += lc.run(_maybe_sync_permissions, sync_run)
        lc.close()
        lc = None

        sync_run.status = 'success'
        sync_run.records_synced = total
        sync_run.completed_at = timezone.now()
        sync_run.save()

        _run_master_hooks()
        logger.info(f"Slow sync complete — {total} records in "
                    f"{(timezone.now() - sync_run.started_at).seconds}s")
    except Exception as e:
        sync_run.status = 'failed'
        sync_run.error_message = str(e)
        sync_run.completed_at = timezone.now()
        sync_run.save()
        logger.error(f"Slow sync failed: {e}", exc_info=True)
    finally:
        if lc is not None:   # Fix 1: never leak a timed-out connection on SOFTECH
            lc.close()
    return sync_run


def _manual_run_in_flight(lane):
    """A manual run of `lane` (or a manual full run, which covers every lane) that
    started within the last hour and is still running."""
    import datetime as _d
    return SyncRun.objects.filter(
        status='running', manual=True, lane__in=[lane, 'full'],
        started_at__gte=timezone.now() - _d.timedelta(minutes=60),
    ).exists()


def _scheduled_fast_sync():
    if _manual_run_in_flight('fast'):
        logger.info('[sync] fast lane tick skipped — a manual run is in flight')
        return None
    return run_fast_sync()


# A plain 60-min interval job first fires 60 min AFTER the scheduler starts, so a scheduler
# restarted more often than that (deploys after merges, sleep/wake) never runs the slow lane:
# on 2026-11-19 it was restarted 13 times between 02:30 and 12:07 and items/customers stayed
# 10 h old. The first run is therefore anchored on the last slow run, not on the restart.
SLOW_LANE_START_DELAY_MIN = 2


def _last_slow_run_start(skip_failed=False):
    """Start time of the latest scheduled-or-manual slow/full run, or None.

    skip_failed: ignore runs that failed (the peak throttle uses this, so a run that lost
    its SOFTECH connection does not start a 3-hour wait; the next tick retries)."""
    qs = SyncRun.objects.filter(lane__in=['slow', 'full'])
    if skip_failed:
        qs = qs.exclude(status='failed')
    return qs.order_by('-started_at').values_list('started_at', flat=True).first()


def _slow_lane_first_run(slow_min, now=None):
    """First fire time for the slow lane: one interval after the last slow run, but never
    sooner than a short delay after start-up (lets the web process and the fast lane settle)."""
    import datetime as _d
    now = now or timezone.now()
    earliest = now + _d.timedelta(minutes=SLOW_LANE_START_DELAY_MIN)
    try:
        last = _last_slow_run_start()
    except Exception as exc:   # DB not ready at start-up: keep the old behaviour
        logger.warning('[scheduler] slow lane: last run unknown (%s) — first run in %s min',
                       exc, slow_min)
        return now + _d.timedelta(minutes=slow_min)
    if last is None:
        return earliest
    return max(earliest, last + _d.timedelta(minutes=slow_min))


def _parse_peak_hours():
    """SYNC_PEAK_HOURS 'H-H' (Cairo local) → (start, end) ints, or None when unset/invalid."""
    from django.conf import settings
    raw = str(getattr(settings, 'SYNC_PEAK_HOURS', '') or '').strip()
    if '-' not in raw:
        return None
    try:
        a, b = raw.split('-', 1)
        return int(a) % 24, int(b) % 24
    except Exception:
        return None


def _in_peak_hours(local_now=None):
    """True when the Cairo-local hour is inside the configured business-hours window."""
    win = _parse_peak_hours()
    if not win:
        return False
    start, end = win
    if start == end:
        return False
    h = (local_now or timezone.localtime()).hour
    return start <= h < end if start < end else (h >= start or h < end)   # end<start wraps midnight


def _slow_tick_throttled(now=None):
    """During peak hours, keep at least SYNC_SLOW_MINUTES_PEAK between slow runs so the heavy
    lane hits SOFTECH less often while employees are busy. Off-peak or unset → never throttles
    (default behaviour). Manual/full runs are never affected. A failed run does not count,
    so after a lost connection the next tick retries instead of waiting the full gap."""
    import datetime as _d
    from django.conf import settings
    now = now or timezone.now()
    if not _in_peak_hours(timezone.localtime(now)):
        return False
    gap = int(getattr(settings, 'SYNC_SLOW_MINUTES_PEAK', 180))
    try:
        last = _last_slow_run_start(skip_failed=True)
    except Exception:
        return False
    if last is None or (now - last) >= _d.timedelta(minutes=gap):
        return False
    logger.info('[sync] slow lane tick throttled — peak hours; last run %d min ago (peak gap %d)',
                int((now - last).total_seconds() // 60), gap)
    return True


def _scheduled_slow_sync():
    if _manual_run_in_flight('slow'):
        logger.info('[sync] slow lane tick skipped — a manual run is in flight')
        return None
    if _slow_tick_throttled():
        return None
    return run_slow_sync()


def run_items_sync(sync_run=None):
    """
    CATALOG lane (on-demand): refresh categories + items + barcodes ONLY — picks
    up NEW items and column updates (pack/unit/cost price, itemtrans validity
    branch/supplier/customer, امر التوريد = no_more_use, archive, tax rates, etc.)
    via the same sync_items upsert the slow lane uses — WITHOUT the heavier
    customers/sales lanes. Used by the manual "مزامنة الأصناف" button and folded
    into the purchasing full-sync so a full run also refreshes the catalog first.
    Read-only on SOFTECH (SELECT). Reuses sync_categories / sync_items /
    sync_item_barcodes.

    sync_run: reuse an already-created SyncRun (so the caller can return its id and
    poll it); one is created when None.
    """
    if sync_run is None:
        sync_run = SyncRun.objects.create(status='running', lane='items', manual=True)
    total = 0

    def _p(phase, message, step):
        # Live phase for the purchasing items-sync toast to poll (3 steps).
        sync_run.progress = {'phase': phase, 'message': message, 'step': step, 'steps': 3}
        try:
            sync_run.save(update_fields=['progress'])
        except Exception:
            pass

    try:
        lc = _LaneConnection()
        _p('categories', 'مزامنة الفئات…', 1)
        total += lc.run(sync_categories, sync_run)
        _p('items', 'مزامنة الأصناف (قد تستغرق ~دقيقتين)…', 2)
        total += lc.run(sync_items, sync_run)
        _p('barcodes', 'مزامنة الباركود…', 3)
        total += lc.run(sync_item_barcodes, sync_run)
        lc.close()

        sync_run.status = 'success'
        sync_run.records_synced = total
        sync_run.completed_at = timezone.now()
        sync_run.progress = {'phase': 'done', 'message': 'اكتملت مزامنة الأصناف', 'step': 3, 'steps': 3}
        sync_run.save()
        logger.info(f"Items sync complete — {total} records in "
                    f"{(timezone.now() - sync_run.started_at).seconds}s")
    except Exception as e:
        sync_run.status = 'failed'
        sync_run.error_message = str(e)
        sync_run.completed_at = timezone.now()
        sync_run.save()
        logger.error(f"Items sync failed: {e}", exc_info=True)
    return sync_run


def _probe_network_health():
    """Scheduler entry point — probe HQ + all operational branches. Never raises."""
    try:
        from apps.sync.network_health import probe_all_nodes
        probe_all_nodes(record=True)
    except Exception as exc:
        logger.warning('[network_health] probe job failed (non-fatal): %s', exc)


# ── sync_branches ─────────────────────────────────────────────────────────────

def sync_branches(conn, sync_run):
    """
    Real columns: branchcode, branchname, branchename, branchaddress, branchphones
    No bractive column — all branches imported as active.
    """
    from django.conf import settings
    hq_setting = str(getattr(settings, 'SOFTECH_HQ_BRANCH_CODE', '') or '').strip()
    cursor = conn.cursor()
    cursor.execute(QUERY_BRANCHES)
    count = 0
    for row in cursor.fetchall():
        try:
            name_en = str(row[2] or row[1] or '')
            name_ar = str(row[1] or '')
            code = str(row[0])
            # Fresh database: the configured HQ branch (SOFTECH_HQ_BRANCH_CODE) arrives as hq
            # when no hq row exists yet — otherwise every hq_code() path would fail until an
            # admin classified it. Every other new branch arrives unclassified (pending): an
            # admin must classify it (hq / retail / closed) before it counts as live.
            is_hq = (bool(hq_setting) and code.strip() == hq_setting
                     and not Branch.objects.filter(kind=Branch.KIND_HQ).exists())
            branch, created = Branch.objects.get_or_create(
                softech_branch_id=code,
                defaults={
                    'name': name_en or name_ar,
                    'name_ar': name_ar,
                    'code': code,
                    'address': str(row[3] or ''),
                    'phone': str(row[4] or ''),
                    'is_active': True,
                    'kind': Branch.KIND_HQ if is_hq else Branch.KIND_PENDING,
                    'is_operational': is_hq,
                }
            )
            if created and not is_hq:
                try:
                    from django.db import transaction
                    from apps.notifications.models import Notification
                    # own savepoint: a database error in the notice rolls back only the notice,
                    # never the caller's transaction (the next branches and the SyncLog still save)
                    with transaction.atomic():
                        Notification.send_to_admins(
                            'branch_pending',
                            '🏷️ فرع جديد بانتظار التصنيف',
                            body=f'ظهر فرع جديد في السيرفر: {branch.name_ar or branch.name} '
                                 f'({branch.code}). صنّفه من إعدادات الفروع.',
                            dedup_key=f'branch_pending:{branch.code}',
                        )
                except Exception as exc:  # never break the sync over a notice
                    logger.warning('branch_pending notification failed: %s', exc)
            if not created:
                # Only sync the canonical ERP fields on subsequent runs.
                # name_ar / address / phone are admin-managed — never overwrite them.
                # is_active / kind / pos_enabled are ALSO admin-curated (SOFTECH has
                # no active flag) — never clobber them here, or closed branches would
                # be silently re-activated every sync.
                branch.name = name_en or name_ar
                branch.code = str(row[0])
                branch.save(update_fields=['name', 'code'])
            count += 1
        except Exception as e:
            logger.warning(f"Branch sync error branchcode={row[0]}: {e}")
    SyncLog.objects.create(sync_run=sync_run, table_name='branches', records_processed=count)
    logger.info(f"Branches synced: {count}")
    return count


# ── sync_categories ───────────────────────────────────────────────────────────

def sync_categories(conn, sync_run):
    """
    Real columns: itemsclassifcode, itemsclassifname, classifnamearabic
    """
    cursor = conn.cursor()
    cursor.execute(QUERY_CATEGORIES)
    rows = cursor.fetchall()

    objs = []
    for row in rows:
        try:
            objs.append(Category(
                softech_id=str(row[0]),
                name=str(row[1] or ''),
                name_ar=str(row[2] or ''),
            ))
        except Exception as e:
            logger.warning(f"Category build error: {e}")

    count = len(objs)
    if objs:
        Category.objects.bulk_create(
            objs,
            update_conflicts=True,
            unique_fields=['softech_id'],
            update_fields=['name', 'name_ar'],
            batch_size=500,
        )
    SyncLog.objects.create(sync_run=sync_run, table_name='itemsclassif', records_processed=count)
    logger.info(f"Categories synced: {count}")
    return count


# ── sync_items ────────────────────────────────────────────────────────────────

def sync_items(conn, sync_run):
    """
    Sync SOFTECHDB9.dbo.items → catalog.Item.

    All classification lookups are pre-loaded as dicts before the item loop
    (zero N+1 queries). New fields added:
      shape (dosage form), origin (country), effect/effect2 (indications),
      unit (pack sub-unit type), active_ingredients (from itemsai junction).
    """
    cursor = conn.cursor()

    # ── 1. personsdata: personcode → personname (supplier name resolution) ───
    person_names: dict[str, str] = {}
    try:
        cursor.execute(
            "SELECT personcode, personname FROM SOFTECHDB9.dbo.personsdata"
            " WHERE personname IS NOT NULL"
        )
        for r in cursor.fetchall():
            code = str(r[0] or '').strip()
            if code:
                person_names[code] = str(r[1] or '').strip()
        logger.info(f"[sync_items] personsdata loaded: {len(person_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] personsdata lookup failed: {exc}")

    # ── 2. itemssuppliers: itemcode → primary suppcode (main_supp='1') ───────
    item_supplier_map: dict[str, str] = {}
    try:
        cursor.execute(
            "SELECT itemcode, suppcode FROM SOFTECHDB9.dbo.itemssuppliers"
            " WHERE main_supp = '1'"
        )
        for r in cursor.fetchall():
            icode = str(r[0] or '').strip()
            scode = str(r[1] or '').strip()
            if icode and scode:
                item_supplier_map[icode] = scode
        logger.info(f"[sync_items] itemssuppliers loaded: {len(item_supplier_map)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemssuppliers lookup failed: {exc}")

    # ── 3. itemsfamily: familycode → (en_name, ar_name) ─────────────────────
    family_names: dict[str, tuple[str, str]] = {}
    try:
        cursor.execute(
            "SELECT familycode, familyname, familynamearabic"
            " FROM SOFTECHDB9.dbo.itemsfamily"
            " WHERE familyname IS NOT NULL AND familyname != ''"
        )
        for r in cursor.fetchall():
            code = str(r[0] or '').strip()
            if code and code not in family_names:
                family_names[code] = (str(r[1] or '').strip(), str(r[2] or '').strip())
        logger.info(f"[sync_items] itemsfamily loaded: {len(family_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemsfamily lookup failed: {exc}")

    # ── 4. itemsproducers: itemproducercode → itemproducername ───────────────
    # itemsproducers is a SIMPLE LOOKUP TABLE (not a mapping table).
    # items.itemproducercode (col 31 of QUERY_ITEMS [16]) is the FK.
    producer_names: dict[str, str] = {}
    try:
        cur2 = conn.cursor()
        cur2.execute(QUERY_ITEMSPRODUCERS)
        for r in cur2.fetchall():
            code = str(r[0] or '').strip()
            name = str(r[1] or '').strip()
            if code and name:
                producer_names[code] = name
        logger.info(f"[sync_items] itemsproducers loaded: {len(producer_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemsproducers lookup failed: {exc}")

    # ── 5. itemstree: cdlcode → (en_name, ar_name)  (medicine category) ─────
    medicine_names: dict[str, tuple[str, str]] = {}
    try:
        cursor.execute(
            "SELECT cdlcode, cdldescr, cdldescrar FROM SOFTECHDB9.dbo.itemstree"
            " WHERE cdldescr IS NOT NULL AND cdldescr != ''"
        )
        for r in cursor.fetchall():
            code = str(r[0] or '').strip()
            if code:
                medicine_names[code] = (str(r[1] or '').strip(), str(r[2] or '').strip())
        logger.info(f"[sync_items] itemstree loaded: {len(medicine_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemstree lookup failed: {exc}")
    try:
        from apps.config.item_types import sync_item_types
        sync_item_types(medicine_names)
    except Exception as exc:
        logger.warning(f"[sync_items] item type map sync failed: {exc}")

    # ── 6. itemshape: itemshapecode → (en_name, ar_name)  (dosage form) ──────
    shape_names: dict[str, tuple[str, str]] = {}
    try:
        cur3 = conn.cursor()
        cur3.execute(QUERY_ITEMSHAPE)
        for r in cur3.fetchall():
            code = str(r[0] or '').strip()
            if code:
                shape_names[code] = (str(r[1] or '').strip(), str(r[2] or '').strip())
        logger.info(f"[sync_items] itemshape loaded: {len(shape_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemshape lookup failed: {exc}")

    # ── 7. itemsorigin: itemorigincode → (en_name, ar_name, imported_flag) ───
    origin_data: dict[str, tuple[str, str, bool]] = {}
    try:
        cur4 = conn.cursor()
        cur4.execute(QUERY_ITEMSORIGIN)
        for r in cur4.fetchall():
            code = str(r[0] or '').strip()
            if code:
                origin_data[code] = (
                    str(r[1] or '').strip(),
                    str(r[2] or '').strip(),
                    str(r[3] or '') == '1',
                )
        logger.info(f"[sync_items] itemsorigin loaded: {len(origin_data)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemsorigin lookup failed: {exc}")

    # ── 8. itemseffect: itemeffectcode → (en_name, ar_name) ──────────────────
    effect_names: dict[str, tuple[str, str]] = {}
    try:
        cur5 = conn.cursor()
        cur5.execute(QUERY_ITEMSEFFECT)
        for r in cur5.fetchall():
            code = str(r[0] or '').strip()
            if code:
                effect_names[code] = (str(r[1] or '').strip(), str(r[2] or '').strip())
        logger.info(f"[sync_items] itemseffect loaded: {len(effect_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemseffect lookup failed: {exc}")

    # ── 9. itemseffect2: itemeffectcode2 → (en_name, ar_name) ────────────────
    effect2_names: dict[str, tuple[str, str]] = {}
    try:
        cur6 = conn.cursor()
        cur6.execute(QUERY_ITEMSEFFECT2)
        for r in cur6.fetchall():
            code = str(r[0] or '').strip()
            if code:
                effect2_names[code] = (str(r[1] or '').strip(), str(r[2] or '').strip())
        logger.info(f"[sync_items] itemseffect2 loaded: {len(effect2_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemseffect2 lookup failed: {exc}")

    # ── 10. itemsunits: unitcode → unitname ───────────────────────────────────
    unit_names: dict[str, str] = {}
    try:
        cur7 = conn.cursor()
        cur7.execute(QUERY_ITEMSUNITS)
        for r in cur7.fetchall():
            code = str(r[0] or '').strip()
            name = str(r[1] or '').strip()
            if code and name:
                unit_names[code] = name
        logger.info(f"[sync_items] itemsunits loaded: {len(unit_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] itemsunits lookup failed: {exc}")

    # ── 11. activeingredients + itemsai: itemcode → comma-sep AI names ───────
    ai_master: dict[int, str] = {}   # aicode → ainame
    item_ai_map: dict[str, list[str]] = {}   # itemcode → [ainame, ...]
    try:
        cur8 = conn.cursor()
        cur8.execute(QUERY_ACTIVE_INGREDIENTS)
        for r in cur8.fetchall():
            try:
                code = int(r[0])
                name = str(r[1] or '').strip()
                if name:
                    ai_master[code] = name
            except (TypeError, ValueError):
                pass
        logger.info(f"[sync_items] activeingredients loaded: {len(ai_master)} entries")

        cur9 = conn.cursor()
        cur9.execute(QUERY_ITEMSAI)
        for r in cur9.fetchall():
            icode = str(r[0] or '').strip()
            try:
                aicode = int(r[1])
            except (TypeError, ValueError):
                continue
            ai_name = ai_master.get(aicode, '')
            if icode and ai_name:
                item_ai_map.setdefault(icode, []).append(ai_name)
        logger.info(f"[sync_items] itemsai mapped: {len(item_ai_map)} items have AI data")
    except Exception as exc:
        logger.warning(f"[sync_items] active ingredients lookup failed: {exc}")

    # ── 12. custdiscpclassif: custdiscpcode → custdiscpdescr ─────────────────
    # Contract discount classification — items.itemstoreclassif FK
    store_classif_names: dict[str, str] = {}
    try:
        cur10 = conn.cursor()
        cur10.execute(QUERY_CUSTDISCPCLASSIF)
        for r in cur10.fetchall():
            code = str(r[0] or '').strip()
            name = str(r[1] or '').strip()
            if code and name:
                store_classif_names[code] = name
        logger.info(f"[sync_items] custdiscpclassif loaded: {len(store_classif_names)} entries")
    except Exception as exc:
        logger.warning(f"[sync_items] custdiscpclassif lookup failed: {exc}")

    # ── 13. Fetch items ───────────────────────────────────────────────────────
    cursor.execute(QUERY_ITEMS)
    rows = cursor.fetchall()

    cat_map = {c.softech_id: c.id for c in Category.objects.only('id', 'softech_id')}

    objs = []
    for row in rows:
        try:
            item_code     = str(row[0] or '').strip()
            # itemnomoreuse='1' → discontinued ("امر التوريد"). Synced but inactive.
            no_more_use   = str(row[8] or '0').strip() == '1'
            # itemarchive=1 → archived (distinct from no_more_use). Also inactive.
            item_archive  = str(row[9] or '0').strip() == '1'
            family_code   = str(row[10] or '').strip()
            med_code      = str(row[12] or '').strip()
            producer_code = str(row[16] or '').strip() if len(row) > 16 else ''
            unit_code     = str(row[17] or '').strip() if len(row) > 17 else ''
            shape_code    = str(row[18] or '').strip() if len(row) > 18 else ''
            origin_code   = str(row[19] or '').strip() if len(row) > 19 else ''
            effect_code   = str(row[20] or '').strip() if len(row) > 20 else ''
            effect_code2  = str(row[21] or '').strip() if len(row) > 21 else ''
            is_stockable    = (int(row[22] or 0) == 1) if len(row) > 22 else True
            insurance_type  = str(row[23] or '').strip() if len(row) > 23 else ''
            item_level      = int(row[24] or 0) if len(row) > 24 else 0
            has_points      = (int(row[25] or 0) == 1) if len(row) > 25 else False
            pack_qty        = max(1, int(row[26] or 1)) if len(row) > 26 else 1
            branch_trans    = str(int(row[27] or 0)) if len(row) > 27 else ''
            supplier_trans  = str(int(row[28] or 0)) if len(row) > 28 else ''
            customer_trans  = str(int(row[29] or 0)) if len(row) > 29 else ''
            nosale_classif  = str(row[30] or '').strip() if len(row) > 30 else ''
            batch_required  = (int(row[39] or 0) == 1) if len(row) > 39 else False  # items.itempartno
            is_fast_moving  = (str(row[31] or '0').strip() == '1') if len(row) > 31 else False
            store_classif   = str(row[32] or '').strip() if len(row) > 32 else ''
            pharmacy_discp   = _to_decimal(row[33]) if len(row) > 33 else Decimal('0')
            additional_discp = _to_decimal(row[34]) if len(row) > 34 else Decimal('0')
            special_discp    = _to_decimal(row[35]) if len(row) > 35 else Decimal('0')
            pos_discp        = _to_decimal(row[36]) if len(row) > 36 else Decimal('0')
            pack_price_tax   = _to_decimal(row[37]) if len(row) > 37 else Decimal('0')
            sale_tax_pct     = _to_decimal(row[38]) if len(row) > 38 else Decimal('0')

            # Supplier: itemssuppliers (main_supp='1') overrides items.suppcode
            raw_supp_code = str(row[5] or '').strip()
            supp_code     = item_supplier_map.get(item_code, raw_supp_code)
            supp_name     = person_names.get(supp_code, '')

            # Producer: direct lookup via items.itemproducercode → itemsproducers
            prod_name = producer_names.get(producer_code, '')

            store_classif_name = store_classif_names.get(store_classif, '') if store_classif else ''
            fam_name_en, fam_name_ar = family_names.get(family_code, ('', '')) if family_code else ('', '')
            med_name_en, med_name_ar = medicine_names.get(med_code, ('', ''))
            shp_name_en, shp_name_ar = shape_names.get(shape_code, ('', '')) if shape_code else ('', '')
            orig_en, orig_ar, is_imported = origin_data.get(origin_code, ('', '', False)) if origin_code else ('', '', False)
            eff_en, eff_ar = effect_names.get(effect_code, ('', '')) if effect_code else ('', '')
            eff2_en, eff2_ar = effect2_names.get(effect_code2, ('', '')) if effect_code2 else ('', '')
            unit_name = unit_names.get(unit_code, '') if unit_code else ''
            ai_csv = ', '.join(item_ai_map.get(item_code, []))

            # items.itembarcode is char(15) — strip spaces then exclude '0' placeholder
            raw_barcode = str(row[3] or '').strip()
            barcode_val = raw_barcode if raw_barcode and raw_barcode not in ('0', '00', '000') else ''

            objs.append(Item(
                softech_id=item_code,
                name=row[1] or '',
                name_scientific=row[2] or '',
                barcode=barcode_val,
                category_id=cat_map.get(str(row[4])) if row[4] else None,
                supplier_code=supp_code,
                supplier_name=supp_name,
                producer_code=producer_code,
                producer_name=prod_name,
                pack_price=_to_decimal(row[6]),   # itemsaleprice  — full-pack retail price
                unit_price=_to_decimal(row[7]),   # unitsaleprice  — per-unit/strip price
                cost_price=_to_decimal(row[15]),  # itemcostprice  — current catalog cost
                family_code=family_code,
                family_name=fam_name_en,
                family_name_ar=fam_name_ar,
                requires_fridge=row[11] == '1',
                medicine_type=med_code,
                medicine_type_name=med_name_en,
                medicine_type_name_ar=med_name_ar,
                shape_code=shape_code,
                shape_name=shp_name_en,
                shape_name_ar=shp_name_ar,
                origin_code=origin_code,
                origin_name=orig_en,
                origin_name_ar=orig_ar,
                is_imported=is_imported,
                effect_code=effect_code,
                effect_name=eff_en,
                effect_name_ar=eff_ar,
                effect_code2=effect_code2,
                effect_name2=eff2_en,
                effect_name2_ar=eff2_ar,
                unit_code=unit_code,
                unit_name=unit_name,
                active_ingredients=ai_csv,
                comment=row[13] or '',
                is_active=not (no_more_use or item_archive),   # discontinued OR archived → inactive
                no_more_use=no_more_use,
                item_archive=item_archive,
                is_stockable=is_stockable,
                batch_required=batch_required,
                is_fast_moving=is_fast_moving,
                insurance_type=insurance_type,
                item_level=item_level,
                has_points=has_points,
                pack_qty=pack_qty,
                branch_trans=branch_trans,
                supplier_trans=supplier_trans,
                customer_trans=customer_trans,
                nosale_classif=nosale_classif,
                store_classif=store_classif,
                store_classif_name=store_classif_name,
                pharmacy_discp=pharmacy_discp,
                additional_discp=additional_discp,
                special_discp=special_discp,
                pos_discp=pos_discp,
                pack_price_tax=pack_price_tax,
                sale_tax_pct=sale_tax_pct,
                # Product-intelligence overlay: normalized universal-search haystack,
                # derived from the same synced fields (never written back to SOFTECH).
                search_name=build_search_name(
                    softech_id=item_code, name=row[1] or '',
                    name_scientific=row[2] or '', barcode=barcode_val,
                ),
            ))
        except Exception as e:
            logger.warning(f"Item build error itemcode={row[0]}: {e}")

    objs = list({o.softech_id: o for o in objs}.values())
    count = len(objs)
    if objs:
        Item.objects.bulk_create(
            objs,
            update_conflicts=True,
            unique_fields=['softech_id'],
            update_fields=[
                'name', 'name_scientific', 'barcode', 'category_id',
                'supplier_code', 'supplier_name',
                'producer_code', 'producer_name',
                'pack_price', 'unit_price', 'cost_price',
                'family_code', 'family_name', 'family_name_ar',
                'requires_fridge',
                'medicine_type', 'medicine_type_name', 'medicine_type_name_ar',
                'shape_code', 'shape_name', 'shape_name_ar',
                'origin_code', 'origin_name', 'origin_name_ar', 'is_imported',
                'effect_code', 'effect_name', 'effect_name_ar',
                'effect_code2', 'effect_name2', 'effect_name2_ar',
                'unit_code', 'unit_name',
                'active_ingredients',
                'comment', 'is_active', 'no_more_use', 'item_archive', 'is_stockable',
                'is_fast_moving', 'insurance_type', 'item_level', 'has_points',
                'pack_qty', 'branch_trans', 'supplier_trans', 'customer_trans',
                'nosale_classif',
                'store_classif', 'store_classif_name',
                'pharmacy_discp', 'additional_discp', 'special_discp', 'pos_discp',
                'pack_price_tax', 'sale_tax_pct',
                'search_name',   # derived overlay, refreshed inline from synced fields
            ],
            batch_size=500,
        )
    SyncLog.objects.create(sync_run=sync_run, table_name='items', records_processed=count)
    logger.info(f"Items synced: {count}")
    return count


# ── sync_item_barcodes ────────────────────────────────────────────────────────

def sync_item_barcodes(conn, sync_run):
    """
    Sync all EAN-13 / GS1 / international barcodes from SOFTECHDB9.dbo.itembarcodes.
    One item can have many barcodes. Inactive barcodes (obsolete='1') are preserved
    with is_active=False so scanners can still identify products by old barcodes.

    SAFETY: SELECT-only from Sybase. Writes go to PostgreSQL only.
    Wrapped in try/except — if the itembarcodes table has a different schema on
    this SOFTECH instance, the sync continues without barcodes (non-fatal).
    """
    cursor = conn.cursor()
    try:
        cursor.execute(QUERY_ITEM_BARCODES)
        rows = cursor.fetchall()
    except Exception as e:
        logger.warning(
            f'sync_item_barcodes: itembarcodes query failed (table may have different '
            f'column names on this SOFTECH instance). Error: {e}'
        )
        return 0

    if not rows:
        logger.info('sync_item_barcodes: 0 rows returned from itembarcodes table')
        return 0

    # Build item_map once — avoids N+1 queries
    item_map = {row.softech_id: row.id for row in Item.objects.only('id', 'softech_id')}

    to_upsert = []
    seen = set()
    for row in rows:
        item_code    = str(row[0] or '').strip()
        barcode      = str(row[1] or '').strip()   # itembarcode column
        block_flag   = str(row[2] or '0').strip()  # blockbarcode: '1'=blocked/inactive
        is_active    = (block_flag != '1')

        item_id = item_map.get(item_code)
        if not item_id or not barcode:
            continue

        key = (item_id, barcode)
        if key in seen:
            continue
        seen.add(key)

        to_upsert.append(ItemBarcode(item_id=item_id, barcode=barcode, is_active=is_active))

    if not to_upsert:
        return 0

    ItemBarcode.objects.bulk_create(
        to_upsert,
        update_conflicts=True,
        unique_fields=['item', 'barcode'],
        update_fields=['is_active'],
        batch_size=1000,
    )
    count = len(to_upsert)
    SyncLog.objects.create(sync_run=sync_run, table_name='itembarcodes', records_processed=count)
    logger.info(f'sync_item_barcodes: {count} barcodes upserted')
    return count


# ── sync_stock ────────────────────────────────────────────────────────────────

# The sold-out reconcile only runs after a pull at least this big, so a partial or
# empty Sybase fetch can never wipe the table.
STOCK_RECONCILE_MIN_ROWS = 1000


def sync_stock(conn, sync_run, full=False):
    """
    stkbal PK: (storecode, itemcode) — branchcode is a column, not part of the key (RD-16)
    Quantity column: nowqty

    Optimisation: this is the largest table (~130k+ rows).
    Old approach: 3 queries × 130k rows ≈ 390,000 DB round-trips → ~6 min.
    New approach: 2 pre-load queries + batched bulk INSERT … ON CONFLICT → ~10 sec.
    P-56: only rows whose quantity / monthly / on-order changed (or are new) are
    written; an unchanged snapshot writes nothing. `last_synced` on a row is
    therefore "last changed"; data freshness reads the SyncRun/SyncLog, not rows.

    Delta sync (doc 40): with SYNC_DELTA_STOCK=on a fast run reads only the rows stamped since the watermark
    (apps/sync/delta.py) unless a full read is due (first run, the daily 04:00 full, `full=True` from the full
    lane, or a failed delta read). The sold-out zeroing below only ever runs on a full read.
    """
    from django.utils import timezone
    from apps.sync import delta
    run_ts = timezone.now()

    mode = delta.stock_mode()
    reason = 'full_lane' if full else ''
    if mode == 'on' and not full:
        reason = delta.stock_full_due() or ''
        if not reason:
            read = delta.delta_write_stock(conn, sync_run)
            if read is not None:
                return read
            reason = 'fallback'

    import time as _time
    t_full = _time.monotonic()
    cursor = conn.cursor()
    cursor.execute(QUERY_STOCK)
    rows = cursor.fetchall()
    full_ms = (_time.monotonic() - t_full) * 1000

    # Pre-load lookup dicts ONCE — avoids N+1 entirely
    item_map   = {i.softech_id: i.id   for i in Item.objects.only('id', 'softech_id')}
    branch_map = {b.softech_branch_id: b.id for b in Branch.objects.only('id', 'softech_branch_id')}

    objs = []
    skipped = 0
    for row in rows:
        item_id   = item_map.get(str(row[0]))
        branch_id = branch_map.get(str(row[1]))
        if not item_id or not branch_id:
            skipped += 1
            continue
        try:
            objs.append(ItemStock(
                item_id=item_id,
                branch_id=branch_id,
                softech_store_code=str(row[2]),
                # rounded to the stored 3 decimals, so the change check below compares like for like
                quantity_on_hand=_to_stock_qty(row[3]),
                monthly_qty=_to_stock_qty(row[4]),
                on_order_qty=_to_stock_qty(row[5]),
            ))
        except Exception as e:
            logger.warning(f"Stock build error itemcode={row[0]}: {e}")

    # Deduplicate on composite key — last-seen wins
    snapshot = {(o.item_id, o.branch_id, o.softech_store_code): o for o in objs}
    count = len(snapshot)

    # Current mirror, to write only what changed.
    current = {
        (i, b, s): (pk, q, m, o)
        for pk, i, b, s, q, m, o in ItemStock.objects.values_list(
            'pk', 'item_id', 'branch_id', 'softech_store_code',
            'quantity_on_hand', 'monthly_qty', 'on_order_qty').iterator(chunk_size=5000)
    }
    changed = [
        o for key, o in snapshot.items()
        if key not in current
        or current[key][1:] != (o.quantity_on_hand, o.monthly_qty, o.on_order_qty)
    ]
    if changed:
        ItemStock.objects.bulk_create(
            changed,
            update_conflicts=True,
            unique_fields=['item', 'branch', 'softech_store_code'],
            update_fields=['quantity_on_hand', 'monthly_qty', 'on_order_qty', 'last_synced'],
            batch_size=1000,
        )

    # ── Reconcile sold-out stock ──────────────────────────────────────────────
    # QUERY_STOCK returns only nowqty > 0, so an (item, store) that fully sold out
    # in SOFTECH simply disappears from the result — its old positive quantity would
    # otherwise linger forever and inflate on-hand stock (and shrink the buy list).
    # Any positive row NOT refreshed this run is now zero in SOFTECH → zero it here.
    # Guard: only reconcile after a healthy pull, so a partial/failed Sybase fetch
    # can never wipe the whole table.
    zeroed = 0
    gone_keys = set()
    if count >= STOCK_RECONCILE_MIN_ROWS:
        gone_keys = {key for key, v in current.items() if v[1] > 0 and key not in snapshot}
        gone = [current[key][0] for key in gone_keys]
        for i in range(0, len(gone), 5000):
            zeroed += (ItemStock.objects.filter(pk__in=gone[i:i + 5000])
                       .update(quantity_on_hand=0, last_synced=run_ts))

    if skipped:
        logger.debug(f"Stock: skipped {skipped} rows (item or branch not found yet)")
    SyncLog.objects.create(sync_run=sync_run, table_name='stkbal', records_processed=count)
    logger.info(f"Stock synced: {count} rows, {len(changed)} changed (zeroed {zeroed} sold-out rows)")

    # Delta sync ON (doc 40 §3.3): a full read resets the watermark and records how many rows the delta runs
    # had left different from SOFTECH (the daily count-and-total check).
    if mode == 'on':
        delta.record_full_on(reason=reason or 'full', changed_keys={(o.item_id, o.branch_id, o.softech_store_code)
                                                                     for o in changed},
                             zeroed_keys=gone_keys, branch_map=branch_map, full_max=delta.max_stamp(rows),
                             rows_full=count, full_ms=full_ms)
    # Delta sync SHADOW (doc 40 §6.1): compare this run's real changes with a "changed since the
    # watermark" read. Writes nothing it reads; off by default (SYNC_DELTA_STOCK).
    elif mode == 'shadow':
        changed_keys = {(o.item_id, o.branch_id, o.softech_store_code) for o in changed}
        new_keys = {k for k in changed_keys if k not in current}
        delta.shadow_stock(conn, changed_keys=(changed_keys - new_keys) | gone_keys, new_keys=new_keys,
                           item_map=item_map, branch_map=branch_map, full_max=delta.max_stamp(rows),
                           rows_full=count, full_ms=full_ms)
    return count


# ── sync_customers ────────────────────────────────────────────────────────────

def _customer_labels(conn):
    """Person-type and channel labels from the two small SOFTECH lookup tables (also cached in our database).
    Returns (pt_map, pc_map, pc_by_classif, ok); ok is False when the lookups could not be read."""
    # ── Pre-load person-type label lookups ────────────────────────────────────
    ok = True
    pt_map: dict = {}   # ptcode → ptdescr
    pc_map: dict = {}   # (ptcode, ptclassifcode) → ptclassifdescr
    pc_by_classif: dict = {}  # ptclassifcode → ptclassifdescr (fallback, ignores ptcode)
    try:
        pt_cur = conn.cursor()
        pt_cur.execute(QUERY_PERSONTYPES)
        for r in pt_cur.fetchall():
            code = str(r[0] or '').strip()
            if code:
                pt_map[code] = str(r[1] or '').strip()   # ptdescr (Arabic)

        pc_cur = conn.cursor()
        pc_cur.execute(QUERY_PERSONTYPESCLASSIF)
        for r in pc_cur.fetchall():
            ptcode  = str(r[0] or '').strip()
            clsf    = str(r[1] or '').strip()
            label   = str(r[2] or '').strip()
            if ptcode and clsf:
                pc_map[(ptcode, clsf)] = label
            if clsf and clsf not in pc_by_classif:
                pc_by_classif[clsf] = label   # first occurrence wins (usually ptcode='01')

        logger.info(
            f"Loaded {len(pt_map)} person types, {len(pc_map)} person classif labels"
        )

        # ── Persist label caches so analytics can resolve labels without a re-sync ──
        try:
            from apps.sync.models import SoftechPersonType, SoftechPersonClassif

            # person types
            pt_objs = [
                SoftechPersonType(ptcode=code, ptdescr=label)
                for code, label in pt_map.items() if code
            ]
            if pt_objs:
                SoftechPersonType.objects.bulk_create(
                    pt_objs,
                    update_conflicts=True,
                    unique_fields=['ptcode'],
                    update_fields=['ptdescr'],
                )

            # person classif (channel labels)
            pc_full: dict = {}  # (ptcode, ptclassifcode) → label  (from pc_map which already has full key)
            for (ptcode, clsf), label in pc_map.items():
                pc_full[(ptcode, clsf)] = label

            pc_objs = [
                SoftechPersonClassif(ptcode=ptcode, ptclassifcode=clsf, ptclassifdescr=label)
                for (ptcode, clsf), label in pc_full.items()
                if ptcode and clsf
            ]
            if pc_objs:
                SoftechPersonClassif.objects.bulk_create(
                    pc_objs,
                    update_conflicts=True,
                    unique_fields=['ptcode', 'ptclassifcode'],
                    update_fields=['ptclassifdescr'],
                )
                # Piece 4: new SOFTECH channel codes get a ChannelBucketMap row
                # (unclassified) + one admin notification. Never blocks the sync.
                try:
                    from apps.forecasting.channels import ensure_channel_rows
                    ensure_channel_rows()
                except Exception as ch_err:
                    logger.warning(f"Channel registry refresh failed: {ch_err}")
            logger.info(
                f"PersonType/Classif label cache: {len(pt_objs)} types, {len(pc_objs)} classifs"
            )
        except Exception as cache_err:
            logger.warning(f"Failed to persist person-type label caches: {cache_err}")

    except Exception as lookup_err:
        logger.warning(f"Person-type lookup pre-load failed: {lookup_err}")
        ok = False

    return pt_map, pc_map, pc_by_classif, ok


def _build_customers(rows, pic_phone_map, labels, branch_map):
    """QUERY_CUSTOMERS rows → unsaved Customer objects, shared by the full read and the delta read so both
    produce the same customer. Returns (with_pic, without_pic, phones seen)."""
    pt_map, pc_map, pc_by_classif = labels[:3]
    objs = []
    synced_phones = set()   # used for batch guest-merge

    for row in rows:
        try:
            branch_code  = str(row[0] or '').strip()
            raw_cust_num = row[1]
            cust_code    = str(int(float(raw_cust_num))) if raw_cust_num is not None else ''
            if not cust_code:
                continue

            # row[10] = lc.phcode — globally unique PIC (e.g. "12HD28")
            pic_code = str(row[10] or '').strip() if len(row) > 10 else ''
            pic_code = pic_code or None  # store None not '' — unique index allows multiple NULLs

            # Extra columns from LEFT JOIN personsdata (may be absent if QUERY_CUSTOMERS
            # is still the old version; guard with len(row) > N)
            order_branch  = str(row[11] or '').strip() if len(row) > 11 else ''
            pt_code       = str(row[12] or '').strip() if len(row) > 12 else ''
            pd_classif    = str(row[13] or '').strip() if len(row) > 13 else ''
            global_code   = str(row[14] or '').strip() if len(row) > 14 else ''

            # Channel: personsdata.ptclassifcode is the ONLY valid source.
            # localcustomers.branchcustclassif stores district/area codes (e.g. 'HD')
            # that do NOT map to persontypesclassif and MUST NOT be used as fallback.
            classif_code = pd_classif  # empty string if customer not in personsdata

            # Label lookups
            pt_label     = pt_map.get(pt_code, '')
            classif_label = (
                pc_map.get((pt_code, classif_code))
                or pc_by_classif.get(classif_code, '')
            )

            # Phones: personphones is primary; localcustomers.mobileno is fallback.
            pic_phones = pic_phone_map.get(pic_code, [])
            if pic_phones:
                phone  = pic_phones[0]
                phone2 = pic_phones[1] if len(pic_phones) > 1 else ''
            else:
                mobile   = str(row[6] or '').strip()
                landline = str(row[7] or '').strip()
                phone    = mobile or landline
                phone2   = landline if mobile else ''

            customer = Customer(
                softech_id=cust_code,
                softech_pic=pic_code,
                name=str(row[2] or '').strip(),
                address=f"{str(row[3] or '')} {str(row[4] or '')}".strip(),
                date_of_birth=_to_date(row[5]),
                preferred_branch_id=branch_map.get(branch_code),
                phone=phone,
                phone_alt=phone2,
                # Person-type tree (authoritative from personsdata)
                softech_ptcode=pt_code,
                softech_ptclassifcode=classif_code,
                person_type_label=pt_label,
                person_classif_label=classif_label,
                softech_global_code=global_code,
                order_branch_code=order_branch,
                is_guest=False,
            )
            if hasattr(Customer, 'is_chronic_softech'):
                customer.is_chronic_softech = bool(row[9])
            if len(row) > 18:            # account state (B7) — absent on an old query layout
                customer.softech_status = str(row[15] or '').strip()[:2]
                customer.softech_locked = bool(row[16])
                customer.softech_deceased = bool(row[17])
                customer.points_enrolled = bool(row[18])
            if len(row) > 19:            # PIC analytics: SOFTECH creation date
                customer.softech_created_at = _to_date(row[19])

            objs.append(customer)
            for p in (phone, phone2):
                if p:
                    synced_phones.add(p)

        except Exception as e:
            logger.warning(f"Customer build error branchcustcode={row[1]}: {e}")

    # ── Deduplicate by softech_pic (PIC is the true unique key) ─────────────────
    seen_pic: dict = {}   # softech_pic → obj
    seen_id:  dict = {}   # softech_id  → obj  (fallback for no-PIC records)
    for obj in objs:
        if obj.softech_pic:
            seen_pic[obj.softech_pic] = obj
        else:
            existing = seen_id.get(obj.softech_id)
            if existing is None or (not existing.phone and obj.phone):
                seen_id[obj.softech_id] = obj

    with_pic    = list(seen_pic.values())
    without_pic = list(seen_id.values())
    return with_pic, without_pic, synced_phones


def _customer_update_fields():
    """The Customer fields SOFTECH owns: what every customers sync writes."""
    update_fields = [
        'softech_id', 'name', 'address', 'date_of_birth', 'preferred_branch_id',
        'phone', 'phone_alt',
        'softech_ptcode', 'softech_ptclassifcode',
        'person_type_label', 'person_classif_label',
        'softech_global_code', 'order_branch_code',
        'is_guest',
        'softech_status', 'softech_locked', 'softech_deceased', 'points_enrolled',
        'softech_created_at',
    ]
    if hasattr(Customer, 'is_chronic_softech'):
        update_fields.append('is_chronic_softech')
    return update_fields


def _write_customers(with_pic, without_pic, update_fields):
    if with_pic:
        Customer.objects.bulk_create(
            with_pic,
            update_conflicts=True,
            unique_fields=['softech_pic'],
            update_fields=update_fields,
            batch_size=2000,
        )
    if without_pic:
        Customer.objects.bulk_create(
            without_pic,
            update_conflicts=True,
            unique_fields=['softech_id'],
            update_fields=[f for f in update_fields if f != 'softech_id'],
            batch_size=2000,
        )


def _merge_guests(synced_phones):
    """Re-link guests to the real customer with the same phone. synced_phones: the phones just read, or None
    for "any guest" (a delta run reads few customers, but a guest may match one that did not change)."""
    # ── Batch guest-merge pass ────────────────────────────────────────────────
    # Instead of one per-row check, find all guest customers whose phones were
    # just synced in one query, then re-link their reservations in bulk.
    if synced_phones is None or synced_phones:
        try:
            from apps.reservations.models import Reservation as _R
            guest_qs = Customer.objects.filter(is_guest=True).exclude(phone='')
            if synced_phones is not None:
                guest_qs = guest_qs.filter(phone__in=synced_phones)
            guests = list(
                guest_qs.values('id', 'phone')
            )
            if guests:
                real_by_phone = {
                    c.phone: c.id
                    for c in Customer.objects.filter(
                        phone__in=[g['phone'] for g in guests],
                        is_guest=False,
                    ).only('id', 'phone')
                }
                merged = 0
                for guest in guests:
                    real_id = real_by_phone.get(guest['phone'])
                    if real_id:
                        updated = _R.objects.filter(customer_id=guest['id']).update(
                            customer_id=real_id
                        )
                        Customer.objects.filter(id=guest['id']).delete()
                        merged += 1
                if merged:
                    logger.info(f"Guest-merge: merged {merged} guest customers")
        except Exception as merge_err:
            logger.warning(f"Batch guest-merge error: {merge_err}")


def sync_customers(conn, sync_run, full=False):
    """
    Sync SOFTECHDB9.dbo.localcustomers → Customer.

    Row layout (QUERY_CUSTOMERS with LEFT JOIN personsdata):
      [0]  lc.branchcode
      [1]  lc.branchcustcode          (softech_id / per-branch sequential number)
      [2]  lc.branchcustname
      [3]  lc.branchcustaddress1
      [4]  lc.branchcustaddress2
      [5]  lc.custdofbirth
      [6]  lc.mobileno
      [7]  lc.branchcustphone
      [8]  lc.branchcustclassif       (branch-level fallback channel code)
      [9]  lc.ischronic
      [10] lc.phcode                  (PIC — global unique customer code)
      [11] lc.orderbranchcode         (default delivery/order branch)
      [12] pd.ptcode                  (person type — from personsdata; NULL if no PIC)
      [13] pd.ptclassifcode           (channel code — AUTHORITATIVE; falls back to row[8])
      [14] pd.personglobalcode        (global person code from personsdata)
      [15..18] lc.phcodestatus, piclock, picdied, picpoints → account state (customers/account_state.py)
      [19] lc.custdate   [20] lc.trans_time   [21] lc.table_dumped  (the last two: delta stamps, doc 40 §4.2)

    Person-type lookups:
      persontypes       ptcode → ptdescr (Arabic label, e.g. '01' → 'عميل')
      persontypesclassif (ptcode, ptclassifcode) → ptclassifdescr (channel label)

    Delta sync (doc 40 §4.2): with SYNC_DELTA_CUSTOMERS=on a run reads only the customers stamped since the
    watermarks (apps/sync/delta.py) unless a full read is due (first run, the first run after 04:00 each day,
    `full=True` from the full lane, or a delta read that could not be used).
    """
    from apps.sync import delta as _delta
    _cust_mode = _delta.customers_mode()
    _reason = 'full_lane' if full else ''
    if _cust_mode == 'on' and not full:
        _reason = _delta.customers_full_due() or ''
        if not _reason:
            read = _delta.delta_write_customers(conn, sync_run)
            if read is not None:
                return read
            _reason = 'fallback'

    labels = _customer_labels(conn)
    if _cust_mode == 'on' and not labels[3]:
        raise RuntimeError('person-type lookups could not be read')   # ON: the next full read is a day away

    # ── Pre-load all phones from personphones keyed by PIC (phcode) ───────────
    pic_phone_map: dict = {}  # phcode → [primary_phone, alt_phone, ...]
    _full_t0 = time.monotonic()
    _phones_max = None        # largest personphones.modif_lastupdate (delta SHADOW watermark)
    if _cust_mode == 'on':    # a delta run also sees blocked phone rows, so ON needs the maximum of all rows
        _on_phones_max = _delta.phones_max(conn)      # read BEFORE the rows: a later change is read again
    try:
        ph_cur = conn.cursor()
        ph_cur.execute(QUERY_CUSTOMER_PHONES)
        for ph_row in ph_cur.fetchall():
            pic   = str(ph_row[0] or '').strip()
            phone = str(ph_row[1] or '').strip()
            if pic and phone:
                pic_phone_map.setdefault(pic, []).append(phone)
            if _cust_mode != 'off' and len(ph_row) > 3:
                st = _delta._stamp(ph_row[3])
                if st is not None and (_phones_max is None or st > _phones_max):
                    _phones_max = st
        logger.info(f"Loaded phones for {len(pic_phone_map)} PICs from personphones")
    except Exception as ph_err:
        if _cust_mode == 'on':   # fallback numbers would stay for a day, not an hour: fail, the next run retries
            raise
        logger.warning(f"personphones pre-load failed (falling back to mobileno): {ph_err}")

    cursor = conn.cursor()
    cursor.execute(QUERY_CUSTOMERS)
    rows = cursor.fetchall()
    _full_ms = (time.monotonic() - _full_t0) * 1000

    branch_map = {
        b.softech_branch_id: b.id
        for b in Branch.objects.only('id', 'softech_branch_id')
    }

    with_pic, without_pic, synced_phones = _build_customers(rows, pic_phone_map, labels, branch_map)
    count = len(with_pic) + len(without_pic)
    update_fields = _customer_update_fields()

    # Delta SHADOW / ON (doc 40 §4.2): note what really changed against our copy BEFORE this read overwrites it.
    _shadow_in = None
    if _cust_mode != 'off':
        try:
            _shadow_in = _delta.customer_changes(with_pic, without_pic, update_fields)
        except Exception as e:
            logger.warning(f"customer delta: change check failed: {e}")

    _write_customers(with_pic, without_pic, update_fields)
    _merge_guests(synced_phones)

    SyncLog.objects.create(
        sync_run=sync_run, table_name='localcustomers', records_processed=count
    )
    logger.info(f"Customers synced: {count}")
    if _shadow_in is not None:
        _changed, _new, _pd_only = _shadow_in
        _delta.shadow_customers(
            conn, changed_keys=_changed, new_keys=_new, personsdata_only=_pd_only,
            full_max={'trans': _delta.sane_max(rows, 20), 'dumped': _delta.sane_max(rows, 21),
                      'phones': _on_phones_max if _cust_mode == 'on' else _phones_max},
            rows_full=len(rows), full_ms=_full_ms, mode=_cust_mode, reason=_reason)
    return count


# ── sync_sales ────────────────────────────────────────────────────────────────

def sync_sales(conn, sync_run, full_history=False, query=None, seen_ids=None):
    """
    Purchase history from stktrans lines.
    Groups lines into invoices by (personcode, branchcode, doccode, docnumber, docdate).
    doccode '115' = sales, '30' = returns (negative qty).

    Optimisation strategy:
      • Pre-load customer/branch/item maps — zero per-row lookups.
      • Process invoices in batches of INVOICE_BATCH:
          1. bulk_create(update_conflicts) for PurchaseHistory headers
          2. One SELECT to reload their PKs
          3. One DELETE to wipe existing lines for those invoices
          4. bulk_create for the new lines
      • This replaces ~2 queries/invoice + ~2 queries/line with
        ~4 queries per batch of 1000 invoices.

    `seen_ids` (optional set): filled with every softech_invoice_id the read returned, for the weekly
    wide re-sync (RD-7) that removes invoices SOFTECH has since deleted.
    """
    INVOICE_BATCH = 1000

    cursor = conn.cursor()
    if query is None:
        query = QUERY_CUSTOMER_SALES_LINES_FULL if full_history else QUERY_CUSTOMER_SALES_LINES_RECENT
    # The stktrans⋈stktransm scan legitimately runs longer than the interactive
    # 30s default; without a generous timeout jConnect aborts fetchall() with
    # JZ0T3 (socket read timeout) and the whole sync fails. Bounded, not unlimited.
    from django.conf import settings as _settings
    cursor.execute(query, timeout=getattr(_settings, 'SYBASE_SYNC_QUERY_TIMEOUT', 300))
    rows = cursor.fetchall()

    if not rows:
        SyncLog.objects.create(sync_run=sync_run, table_name='stktrans', records_processed=0)
        return 0

    # ── Pre-load lookup dicts once ────────────────────────────────────────────
    # Buyer = the invoice PIC (sm.phcode → Customer.softech_pic); no PIC → the account's
    # placeholder (st.personcode). Never personcode → Customer.softech_id (a per-branch PIC
    # serial — that linked invoices to random people until 2026-10-28).
    from apps.customers.account_link import CustomerLinker
    linker = CustomerLinker(conn)
    linker.prepare({str(r[0]).strip() for r in rows})

    # sm.ptcode [13] and sm.ptclassifcode [14] are read directly from each invoice row —
    # these are the AUTHORITATIVE source for sales channel (قناة البيع / نوع العميل).
    # No customer-side lookup needed; the classification is stamped on the invoice itself.

    branch_map = {b.softech_branch_id: b.id for b in Branch.objects.only('id', 'softech_branch_id')}
    item_map   = {i.softech_id: i.id   for i in Item.objects.only('id', 'softech_id')}

    # Group Sybase rows → invoice buckets.
    # docnumber is normalised to an integer string (Sybase may return it as
    # Decimal / float, e.g. 500123.0 → "500123") so the softech_invoice_id
    # never changes format between sync runs.
    def _norm_docnum(v):
        """'400022.0' → '400022'; '400022' → '400022'; None → 'nonum'."""
        if v is None:
            return 'nonum'
        try:
            return str(int(float(str(v))))
        except (ValueError, OverflowError):
            return str(v).strip()

    invoices = defaultdict(list)
    for row in rows:
        key = (
            str(row[0]).strip(),   # personcode
            str(row[1]),           # branchcode
            str(row[2]),           # doccode
            _norm_docnum(row[3]),  # docnumber — normalised integer string
            row[4],                # docdate
        )
        invoices[key].append(row)
        if seen_ids is not None:
            # "seen" = SOFTECH returned it, whatever happens to it below (a skipped / unresolved invoice
            # must never look deleted). Same id rule as inv_id further down.
            _dd = row[4]
            if isinstance(_dd, _dt.datetime):
                _dd = timezone.localtime(_dd) if timezone.is_aware(_dd) else _dd
                _ds = _dd.strftime('%Y%m%d')
            else:
                _ds = str(_dd)[:10].replace('-', '') if _dd else 'nodate'
            seen_ids.add(f"{key[1]}-{key[2]}-{key[3]}-{_ds}")

    total_count = 0
    invoice_items = list(invoices.items())

    for batch_start in range(0, len(invoice_items), INVOICE_BATCH):
        batch = invoice_items[batch_start : batch_start + INVOICE_BATCH]

        header_by_invid = {}   # softech_invoice_id → PurchaseHistory (dedup within batch)
        lines_by_inv_id = {}   # softech_invoice_id → [(item_id, qty, price, total, cost)]

        for (personcode, branchcode, doccode, docnumber, docdate), lines in batch:
            # docnumber is already normalised (integer string) from the grouping step.
            try:
                inv_pic     = str(lines[0][11] or '').strip() if len(lines[0]) > 11 else ''
                customer_id = linker.resolve(inv_pic, personcode)
                branch_id   = branch_map.get(branchcode)
                if not customer_id or not branch_id:
                    continue

                # STABLE calendar-date key for the invoice id. docdate from SOFTECH is
                # a naive Cairo-local date (midnight); if a tz-aware value ever arrives,
                # localise it FIRST so the date never shifts across the UTC boundary —
                # otherwise the same invoice gets two ids (…-0530 / …-0531) and the
                # upsert can't dedupe, doubling every overlap-month invoice.
                if isinstance(docdate, _dt.datetime):
                    dd = timezone.localtime(docdate) if timezone.is_aware(docdate) else docdate
                    date_str = dd.strftime('%Y%m%d')
                else:
                    date_str = str(docdate)[:10].replace('-', '') if docdate else 'nodate'
                inv_id = f"{branchcode}-{doccode}-{docnumber}-{date_str}"

                total    = sum(_to_decimal(l[8]) for l in lines)
                usercode = next(
                    (str(l[10] or '').strip() for l in lines if len(l) > 10 and l[10]),
                    ''
                )
                # st.storecode — warehouse/store code (index 9); take from first line
                store_code = str(lines[0][9] or '').strip() if lines and len(lines[0]) > 9 else ''
                # sm.cust_branch_code — customer ordering branch (index 12); take first non-empty
                cust_branch_code = next(
                    (str(l[12] or '').strip() for l in lines if len(l) > 12 and l[12]),
                    ''
                )

                # sm.ptclassifcode [14] — AUTHORITATIVE channel code stamped on this invoice
                #   by SOFTECH at sale time (e.g. '91'=نقدى, '90'=Delivery, '10'=تعاقدات).
                # sm.ptcode        [13] — person-type code on this invoice (e.g. '10'=عميل).
                # sm.phcode        [11] — customer PIC (same as localcustomers.phcode, e.g.
                #   "01HD14"). Stored in softech_phcode so analytics can count distinct PICs
                #   from invoice data directly instead of traversing customer__softech_pic,
                #   which under-counts because personcode 1500/1510 (anonymous walk-in/delivery)
                #   all map to the same two Customer records regardless of the invoice PIC.
                channel     = str(lines[0][14] or '').strip() if len(lines[0]) > 14 else ''
                person_type = str(lines[0][13] or '').strip() if len(lines[0]) > 13 else ''
                phcode      = str(lines[0][11] or '').strip() if len(lines[0]) > 11 else ''

                # st.trans_time [16] — actual clock time of the transaction.
                # stktransm.docdate stores only the date (midnight), so hour-of-day
                # analytics must use trans_time instead. Take from the first line.
                raw_trans_time = lines[0][16] if len(lines[0]) > 16 else None
                trans_time = raw_trans_time if isinstance(raw_trans_time, _dt.datetime) else None

                line_tuples = []
                for l in lines:
                    item_id = item_map.get(str(l[5]))   # None if item not in catalog
                    # l[15] = st.newcostprice — running weighted-average cost at time of transaction.
                    # This is the authoritative COGS value; Item.cost_price diverges
                    # over time as catalog prices are updated on every sync.
                    # item_id may be None for archived/discontinued items — still save the
                    # line so revenue and COGS totals match SOFTECH exactly (item FK is nullable).
                    cost_at_sale = _to_decimal(l[15]) if len(l) > 15 else _to_decimal(0)
                    # [17] itemsaleprice(list) [18] pharmacydiscp [19] additionaldiscp
                    # [17] itemsaleprice (tax-INCLUSIVE list) [18] pharmacydiscp [19] additionaldiscp
                    # [20] custdiscp [21] specialdiscp — customer discount derived from list vs paid.
                    # (bonusqty removed: it's a PURCHASING column, not on sales 115/30.)
                    disc = lambda i: _to_decimal(l[i]) if len(l) > i else _to_decimal(0)
                    line_tuples.append((item_id, _to_decimal(l[6]),
                                        _to_decimal(l[7]), _to_decimal(l[8]),
                                        cost_at_sale,
                                        disc(17), disc(18), disc(19), disc(20), disc(21)))

                # Merge rows that collapse to the same softech_invoice_id within this
                # batch (invoice split across docdate time components / personcode) —
                # otherwise the ON CONFLICT upsert rejects the duplicate key.
                if inv_id in header_by_invid:
                    header_by_invid[inv_id].total_amount += total
                    lines_by_inv_id[inv_id].extend(line_tuples)
                else:
                    header_by_invid[inv_id] = PurchaseHistory(
                        softech_invoice_id=inv_id,
                        customer_id=customer_id,
                        branch_id=branch_id,
                        invoice_date=_aware(docdate),
                        trans_time=_aware(trans_time),
                        total_amount=total,
                        doc_code=doccode,
                        docnumber=docnumber,  # normalised integer string
                        softech_user=usercode,
                        sales_channel=channel,        # sm.ptclassifcode — e.g. '91', '90', '10'
                        sales_person_type=person_type, # sm.ptcode — e.g. '10', '11'
                        store_code=store_code,
                        cust_branch_code=cust_branch_code,
                        softech_phcode=phcode,         # sm.phcode — customer PIC per invoice
                        softech_personcode=personcode, # st.personcode — sales account
                    )
                    lines_by_inv_id[inv_id] = line_tuples

            except Exception as e:
                logger.warning(f"Sales build error: {e}")

        header_objs = list(header_by_invid.values())
        if not header_objs:
            continue
        _write_sales_batch(header_objs, lines_by_inv_id)
        total_count += len(header_objs)

    SyncLog.objects.create(sync_run=sync_run, table_name='stktrans', records_processed=total_count)
    logger.info(f"Sales invoices synced: {total_count}")
    return total_count


# Two overlapping sync_sales runs over the same days (two schedulers on 9 Oct 2026, or today's fast lane
# vs the 03:45 catch-up / a manual backfill) each deleted the lines and then each inserted them: every
# document of 1–7 Oct 2026 ended with its lines twice (+2.07 M). One batch = one transaction holding this
# lock, so a second writer waits, then deletes the first writer's lines and inserts its own — never both.
SALES_LINES_LOCK_KEY = 7_402_115


def _write_sales_batch(header_objs, lines_by_inv_id):
    """Upsert headers, then replace their lines — atomically and serialised against every other sales writer."""
    from django.db import connection, transaction
    with transaction.atomic():
        with connection.cursor() as cur:
            cur.execute('SELECT pg_advisory_xact_lock(%s)', [SALES_LINES_LOCK_KEY])
        _write_sales_batch_locked(header_objs, lines_by_inv_id)


def _write_sales_batch_locked(header_objs, lines_by_inv_id):
    """Steps 1–4 of a batch; the caller holds the transaction and SALES_LINES_LOCK_KEY."""
    # ── 1. Bulk upsert invoice headers ────────────────────────────────────
    PurchaseHistory.objects.bulk_create(
        header_objs,
        update_conflicts=True,
        unique_fields=['softech_invoice_id'],
        update_fields=[
            'customer_id', 'branch_id', 'invoice_date', 'trans_time',
            'total_amount', 'doc_code', 'docnumber', 'softech_user',
            'sales_channel', 'sales_person_type',
            'store_code', 'cust_branch_code',
            'softech_phcode', 'softech_personcode',
        ],
        batch_size=500,
    )

    # ── 2. Reload PKs (bulk_create may not populate all PKs on upsert) ───
    inv_ids = [obj.softech_invoice_id for obj in header_objs]
    pk_map  = {
        h.softech_invoice_id: h.id
        for h in PurchaseHistory.objects.filter(
            softech_invoice_id__in=inv_ids
        ).only('id', 'softech_invoice_id')
    }

    # ── 3. Delete existing lines for these invoices ───────────────────────
    PurchaseHistoryLine.objects.filter(
        purchase_id__in=pk_map.values()
    ).delete()

    # ── 4. Bulk create fresh lines ────────────────────────────────────────
    line_objs = []
    for inv_id, line_tuples in lines_by_inv_id.items():
        pk = pk_map.get(inv_id)
        if not pk:
            continue
        for (l_item_id, qty, price, total, cost_at_sale,
             list_price, dp_pharm, dp_addl, dp_cust, dp_spec) in line_tuples:
            line_objs.append(PurchaseHistoryLine(
                purchase_id=pk,
                item_id=l_item_id,
                quantity=qty,
                unit_price=price,
                line_total=total,
                cost_at_sale=cost_at_sale,  # stktrans.newcostprice — weighted-avg cost at time of transaction
                list_price=list_price,
                disc_pharmacy_pct=dp_pharm,
                disc_additional_pct=dp_addl,
                disc_customer_pct=dp_cust,
                disc_special_pct=dp_spec,
            ))
    if line_objs:
        PurchaseHistoryLine.objects.bulk_create(line_objs, batch_size=2000)


# ── sync_users ────────────────────────────────────────────────────────────────

def sync_users(conn, sync_run):
    """
    Sync ERP users into the local ERPUser cache table.

    Does NOT create Django users or StaffProfiles — that's done explicitly by
    admins via the user-management UI. ERPUser is only a lookup cache used to
    validate that a username exists in SOFTECH before creating a local account.

    Real columns: userid, usercode, usergroup, user_nomore, branchcode, storecode
    user_nomore=0 means active.
    """
    from apps.users.models import ERPUser

    cursor = conn.cursor()
    cursor.execute(QUERY_USERS)
    rows = cursor.fetchall()

    objs = []
    for row in rows:
        try:
            # Row: [0] userid  [1] usercode  [2] usergroup  [3] user_nomore
            #       [4] branchcode  [5] storecode
            # Some rows may have extra columns (full_name etc.) from extended queries.
            login = str(row[1] or row[0]).strip()
            if not login:
                continue
            objs.append(ERPUser(
                username=login,
                user_id=str(row[0] or '').strip(),
                user_group=str(row[2] or '').strip(),
                branch_code=str(row[4] or '').strip(),
                full_name=str(row[6] or '').strip() if len(row) > 6 else '',
                is_active=(str(row[3] or '1').strip() == '0'),   # user_nomore='0' → active
            ))
        except Exception as e:
            logger.warning(f"ERP user build error userid={row[0]}: {e}")

    count = len(objs)
    if objs:
        ERPUser.objects.bulk_create(
            objs,
            update_conflicts=True,
            unique_fields=['username'],
            update_fields=['user_id', 'user_group', 'branch_code', 'full_name', 'is_active'],
            batch_size=200,
        )
    SyncLog.objects.create(sync_run=sync_run, table_name='users', records_processed=count)
    logger.info(f"ERP Users synced: {count}")
    return count


# ── ERP permission mirror (usergroups / mitems / mglevels) ────────────────────

def _b(v):
    """SOFTECH stores permission flags as smallint 0/1 OR varchar '1'/'0'."""
    s = str(v).strip()
    return s in ('1', '1.0', 'True', 'true')


def sync_erp_permissions(conn, sync_run):
    """
    Mirror the SOFTECH authorization model into Django (read-only reference):
      usergroups → ErpUserGroup
      mitems     → ErpScreen
      mglevels   → ErpGroupPermission (group × screen × 12 action flags)

    Lets Django later DERIVE effective module permissions per user from their
    ERP group. Never writes back to SOFTECH.
    """
    from apps.users.models import ErpUserGroup, ErpScreen, ErpGroupPermission
    from apps.sync.sybase_queries import (
        QUERY_ERP_USERGROUPS, QUERY_ERP_SCREENS, QUERY_ERP_GROUPPERMS,
    )
    total = 0

    # 1) usergroups
    try:
        cur = conn.cursor()
        cur.execute(QUERY_ERP_USERGROUPS)
        groups = []
        for r in cur.fetchall():
            try:
                groups.append(ErpUserGroup(
                    usergroup=int(r[0]),
                    name=str(r[1] or '').strip(),
                    is_blocked=_b(r[2]),
                ))
            except Exception:
                continue
        if groups:
            ErpUserGroup.objects.bulk_create(
                groups, update_conflicts=True, unique_fields=['usergroup'],
                update_fields=['name', 'is_blocked'], batch_size=100,
            )
        total += len(groups)
        logger.info(f"[perms] usergroups synced: {len(groups)}")
    except Exception as exc:
        logger.error(f"[perms] usergroups sync failed: {exc}")

    # 2) mitems (screens)
    try:
        cur = conn.cursor()
        cur.execute(QUERY_ERP_SCREENS)
        screens = []
        for r in cur.fetchall():
            name = str(r[0] or '').strip()
            if not name:
                continue
            screens.append(ErpScreen(
                mitemname=name,
                descr_ar=str(r[1] or '').strip()[:120],
                descr_en=str(r[2] or '').strip()[:120],
                system=str(r[3] or '').strip()[:4],
                subsystem=str(r[4] or '').strip()[:20],
                item_order=int(r[5] or 0),
            ))
        # de-dup by mitemname (catalog can contain dup rows)
        screens = list({s.mitemname: s for s in screens}.values())
        if screens:
            ErpScreen.objects.bulk_create(
                screens, update_conflicts=True, unique_fields=['mitemname'],
                update_fields=['descr_ar', 'descr_en', 'system', 'subsystem', 'item_order'],
                batch_size=500,
            )
        total += len(screens)
        logger.info(f"[perms] screens synced: {len(screens)}")
    except Exception as exc:
        logger.error(f"[perms] screens sync failed: {exc}")

    # 3) mglevels (group × screen permissions)
    try:
        group_map = {g.usergroup: g.id for g in ErpUserGroup.objects.all()}
        cur = conn.cursor()
        cur.execute(QUERY_ERP_GROUPPERMS)
        perms = []
        for r in cur.fetchall():
            try:
                gid = group_map.get(int(r[0]))
            except Exception:
                gid = None
            name = str(r[1] or '').strip()
            if not gid or not name:
                continue
            perms.append(ErpGroupPermission(
                group_id=gid, mitemname=name,
                can_enable=_b(r[2]),  can_show=_b(r[3]),  can_retrieve=_b(r[4]),
                can_save=_b(r[5]),    can_datain=_b(r[6]), can_print=_b(r[7]),
                can_scan=_b(r[8]),    can_data=_b(r[9]),   can_money=_b(r[10]),
                can_cost=_b(r[11]),   can_brmb=_b(r[12]),  can_scanedit=_b(r[13]),
            ))
        # de-dup by (group, mitemname)
        perms = list({(p.group_id, p.mitemname): p for p in perms}.values())
        if perms:
            ErpGroupPermission.objects.bulk_create(
                perms, update_conflicts=True,
                unique_fields=['group', 'mitemname'],
                update_fields=[
                    'can_enable', 'can_show', 'can_retrieve', 'can_save', 'can_datain',
                    'can_print', 'can_scan', 'can_data', 'can_money', 'can_cost',
                    'can_brmb', 'can_scanedit',
                ],
                batch_size=500,
            )
        total += len(perms)
        logger.info(f"[perms] group permissions synced: {len(perms)}")
    except Exception as exc:
        logger.error(f"[perms] mglevels sync failed: {exc}")

    SyncLog.objects.create(sync_run=sync_run, table_name='erp_permissions', records_processed=total)
    return total


# ── finance snapshot helper ───────────────────────────────────────────────────

def _sync_finance_snapshots():
    """
    Fast finance P&L snapshot refresh — called after every 30-minute sync cycle.

    Runs snapshot-only sync (skip_journal=True, skip_inventory=True) for:
      • The current calendar month (always)
      • The previous calendar month (only during the first 5 days — late corrections)

    Each month takes ~1–3 seconds (one stktrans GROUP BY query via a fresh
    Sybase connection).  Journal and inventory scans are skipped to keep the
    scheduler load minimal; those are run manually via:
        python manage.py sync_finance --months N

    The FinanceSyncEngine opens its own connection and closes it on completion.
    """
    import datetime as _dt2
    from apps.finance.engine.sync_engine import FinanceSyncEngine

    today = _dt2.date.today()
    months_to_sync = [(today.year, today.month)]

    # Include previous month during first 5 days (supplier returns / corrections
    # for month-end documents may arrive a few days late in SOFTECH).
    if today.day <= 5:
        prev = today.replace(day=1) - _dt2.timedelta(days=1)
        months_to_sync.append((prev.year, prev.month))

    for yr, mo in months_to_sync:
        try:
            engine = FinanceSyncEngine(
                year=yr,
                month=mo,
                # Fast path: only P&L snapshot from stktrans GROUP BY.
                # Journal, inventory, expenses, treasury are skipped in the
                # scheduler cycle to keep the 30-min run under 5 seconds.
                # Run these manually: python manage.py sync_finance --months 3
                skip_coa=True,
                skip_journal=True,
                skip_inventory=True,
                skip_expenses=True,
                skip_treasury=True,
            )
            stats = engine.run()
            logger.info(
                f"[finance-snap] {yr}-{mo:02d} OK — "
                f"created={stats.get('snapshots_created', 0)} "
                f"updated={stats.get('snapshots_updated', 0)}"
            )
        except Exception as exc:
            logger.warning(f"[finance-snap] {yr}-{mo:02d} failed: {exc}")


def _run_finance_nightly_sync(months=3):
    """P-43: nightly full finance mirror (P&L, journal, inventory estimate, expenses,
    treasury) for the last `months` calendar months, oldest first — what used to need a
    manual `sync_finance --months 3`. SELECT-only on SOFTECH. Each month gets its own
    connection; a month that loses the connection is retried once (P-56 rule), any
    other failure is logged and the next month still runs."""
    import datetime as _dt2
    from apps.finance.engine.sync_engine import FinanceSyncEngine
    from apps.finance.models import FinanceSyncRun

    cur = _dt2.date.today().replace(day=1)
    periods = []
    for _ in range(months):
        periods.append((cur.year, cur.month))
        cur = (cur - _dt2.timedelta(days=1)).replace(day=1)
    for yr, mo in reversed(periods):
        for attempt in (1, 2):
            run = FinanceSyncRun.objects.create(sync_type='incremental', status='running',
                                                triggered_by='scheduler:finance_nightly_sync')
            try:
                FinanceSyncEngine(year=yr, month=mo, sync_run=run).run()
                break
            except Exception as exc:
                FinanceSyncRun.objects.filter(pk=run.pk, status='running').update(
                    status='failed', finished_at=timezone.now())
                if attempt == 1 and _is_connection_error(exc):
                    logger.warning('[finance-nightly] %s-%02d lost the connection — retrying once', yr, mo)
                    continue
                logger.error('[finance-nightly] %s-%02d failed: %s', yr, mo, exc)
                break


def _gl_drafting_window(today=None):
    """First day of the earliest OPEN month among the last two (previous, current) -> yesterday.
    Months with no FinancialPeriod row count as open (same rule as the drafting engine)."""
    from apps.finance.gl import drafting
    today = today or _dt.date.today()
    cur = today.replace(day=1)
    prev = (cur - _dt.timedelta(days=1)).replace(day=1)
    start = next((m for m in (prev, cur) if drafting.accepts_postings(m)), cur)
    return start, today - _dt.timedelta(days=1)


_gl_drafting_off_logged = False


def _run_gl_drafting():
    """Daily finance-gl drafting (08:30, after the 07:30 morning chain refreshed the A/P mirror):
    SOFTECH source documents -> draft ledger entries. SELECT-only on SOFTECH; a run that is
    already active (draft-now button) is logged and skipped. OFF unless
    settings.GL_DRAFTING_SCHEDULE_ENABLED (Ruling P22); the draft-now button is not affected."""
    global _gl_drafting_off_logged
    from django.conf import settings
    if not getattr(settings, 'GL_DRAFTING_SCHEDULE_ENABLED', False):
        if not _gl_drafting_off_logged:
            logger.info('[gl_drafting] scheduled drafting is off (GL_DRAFTING_SCHEDULE_ENABLED=False)')
            _gl_drafting_off_logged = True
        return None
    from apps.finance.gl import drafting
    d1, d2 = _gl_drafting_window()
    if d2 < d1:
        logger.info('[gl_drafting] empty window %s..%s - nothing to do', d1, d2)
        return None
    try:
        run = drafting.start_run(triggered_by='scheduler', date_from=d1, date_to=d2, source_types=[])
    except drafting.DraftBusy:
        logger.warning('[gl_drafting] another drafting run is active - skipped')
        return None
    try:
        return drafting.draft_range(d1, d2, run=run)
    except Exception as exc:
        logger.exception('[gl_drafting] run %s crashed', run.pk)
        drafting.mark_failed(run.pk, exc)
        return None


_parity_recheck_off_logged = False


def _run_softech_parity_recheck():
    """Daily 07:30 Cairo: recheck unchecked parity cases and those first checked yesterday
    (apps/softech_parallel). SELECT-only on SOFTECH. OFF unless settings.SOFTECH_PARITY_RECHECK_ENABLED."""
    global _parity_recheck_off_logged
    from django.conf import settings
    if not getattr(settings, 'SOFTECH_PARITY_RECHECK_ENABLED', False):
        if not _parity_recheck_off_logged:
            logger.info('[softech_parity] scheduled recheck is off (SOFTECH_PARITY_RECHECK_ENABLED=False)')
            _parity_recheck_off_logged = True
        return None
    from apps.softech_parallel.management.commands.softech_parity_recheck import run
    try:
        return run()
    except Exception:
        logger.exception('[softech_parity] recheck crashed')
        return None


_gl_compare_off_logged = False
GL_COMPARE_FROM = _dt.date(2026, 1, 1)


def _gl_compare_months():
    """Open month periods from January 2026 that hold at least one approved or reversed entry (an empty
    ledger has nothing to compare). Never creates a period."""
    from apps.finance.gl.balances import COUNTED
    from apps.finance.models import FinancialPeriod, LedgerEntry
    out = []
    for p in FinancialPeriod.objects.filter(period_type='month', status='open',
                                            period_start__gte=GL_COMPARE_FROM).order_by('period_start'):
        if LedgerEntry.objects.filter(status__in=COUNTED, entry_date__gte=p.period_start,
                                      entry_date__lte=p.period_end).exists():
            out.append(p)
    return out


def _run_gl_compare_refresh():
    """Nightly ledger-vs-SOFTECH comparison (03:30, after the 02:15 finance sync): `compare.refresh` for
    every open month from January 2026. SELECT-only on SOFTECH. A month that fails is logged and skipped;
    a month whose refresh is already running (the screen's button) is logged and skipped. Shares the OFF
    switch of scheduled drafting, settings.GL_DRAFTING_SCHEDULE_ENABLED (Ruling P22): SOFTECH reads for a
    ledger that is not live yet are waste. The screen's refresh button is not affected."""
    global _gl_compare_off_logged
    from django.conf import settings
    if not getattr(settings, 'GL_DRAFTING_SCHEDULE_ENABLED', False):
        if not _gl_compare_off_logged:
            logger.info('[gl_compare] scheduled comparison is off (GL_DRAFTING_SCHEDULE_ENABLED=False)')
            _gl_compare_off_logged = True
        return None
    from apps.finance.gl import compare
    done = 0
    for period in _gl_compare_months():
        try:
            compare.refresh(period, user=None)
            done += 1
        except compare.RefreshBusy:
            logger.warning('[gl_compare] another refresh is running - %s skipped', period.label or period.pk)
        except Exception:
            logger.exception('[gl_compare] %s failed - skipped', period.label or period.pk)
    return done


def _run_gl_compare_catchup():
    """Once, a few minutes after the scheduler starts: run the comparison when the last one is over a day old."""
    from django.utils import timezone
    from apps.finance.models import GLComparisonLine
    last = (GLComparisonLine.objects.order_by('-computed_at')
            .values_list('computed_at', flat=True).first())
    if last is not None and timezone.now() - last < _dt.timedelta(days=1):
        return None
    return _run_gl_compare_refresh()


def _run_bi_rebuild_recent():
    """Nightly owner-BI rebuild of the last 3 months (apps/bi/actuals.rebuild_recent): reads the
    back-filled snapshots / closed GL months, writes ActualMonth only. Nothing to SOFTECH."""
    from apps.bi import actuals
    try:
        return actuals.rebuild_recent()
    except Exception:
        logger.exception('[bi_rebuild] nightly rebuild failed')
        return None


def _run_bi_capture_month_end():
    """Owner-BI month-end capture (apps/bi/working_capital.capture): snapshot receivables (P-41),
    payables (P-42) and the P-40 cash entry for the month that just ended, while any is missing.
    Day 1 does the work, day 2 retries a partial capture (a no-op once complete). PostgreSQL only;
    nothing read from or written to SOFTECH."""
    from apps.bi import working_capital
    done = []
    try:
        for y, m in working_capital.capture_due(timezone.localdate()):
            try:
                done.append({'month': f'{y}-{m:02d}', **working_capital.capture(y, m)})
            except Exception:
                logger.exception('[bi_capture] month-end capture %s-%02d failed', y, m)
        return done
    except Exception:
        logger.exception('[bi_capture] month-end capture failed')
        return None


# ── ERP match polling ─────────────────────────────────────────────────────────

# 96 polls × 30 min = 48 hours maximum wait before marking timeout
_ERP_MATCH_MAX_ATTEMPTS = 96


def _poll_erp_matches():
    """
    Called inside every run_full_sync() cycle (every 30 min).

    Finds all TransferRequests in state sent_to_erp with erp_match_status='pending'
    and an erp_reference set, then runs ERPMatcher on each one.

    ABSOLUTE RULE: SELECT ONLY on Sybase. Never INSERT/UPDATE/DELETE.
    All writes go to PostgreSQL (TransferRequest fields + chatter + notifications).
    """
    from apps.transfers.models import TransferRequest, TransferRequestMessage
    from apps.transfers.erp_matcher import ERPMatcher, apply_match_result, ERP_MATCH_UPDATE_FIELDS
    from django.utils import timezone

    pending_qs = TransferRequest.objects.filter(
        status='sent_to_erp',
        erp_match_status='pending',
    ).exclude(erp_reference='').select_related(
        'supplying_branch', 'requesting_branch',
    )

    # One SOFTECH login for the whole cycle (doc 30 F4 — was one per transfer).
    # If the shared connection drops, reconnect and retry that transfer once, so a
    # lost link is never recorded as "document not found".
    from config.sybase import get_sybase_connection
    shared = {'conn': None}

    def _conn():
        if shared['conn'] is None:
            shared['conn'] = get_sybase_connection()
        return shared['conn']

    def _drop():
        if shared['conn'] is not None:
            try:
                shared['conn'].close()
            except Exception:
                pass
        shared['conn'] = None

    try:
        return _poll_erp_matches_loop(pending_qs, _conn, _drop, ERPMatcher, apply_match_result,
                                      ERP_MATCH_UPDATE_FIELDS, TransferRequestMessage)
    finally:
        _drop()


def _poll_erp_matches_loop(pending_qs, _conn, _drop, ERPMatcher, apply_match_result,
                           ERP_MATCH_UPDATE_FIELDS, TransferRequestMessage):
    checked = 0
    for tr in pending_qs:
        try:
            try:
                conn = _conn()
            except Exception as exc:
                logger.warning(f'_poll_erp_matches: SOFTECH not reachable, stopping cycle: {exc}')
                break
            matcher = ERPMatcher(tr, conn=conn)
            result = matcher.run()
            if matcher.shared_conn_failed:
                _drop()
                try:
                    matcher = ERPMatcher(tr, conn=_conn())
                except Exception as exc:
                    logger.warning(f'_poll_erp_matches: reconnect failed, stopping cycle: {exc}')
                    break
                result = matcher.run()
                if matcher.shared_conn_failed:
                    _drop()
                    logger.warning(f'_poll_erp_matches: SOFTECH error on retry for TR {tr.request_number}; '
                                   f'left pending for the next cycle')
                    continue
            apply_match_result(tr, result)

            match_status = result['status']

            # Timeout guard — give up after MAX_ATTEMPTS regardless of status
            if (tr.erp_check_attempts or 0) >= _ERP_MATCH_MAX_ATTEMPTS and match_status not in ('matched',):
                tr.erp_match_status  = 'timeout'
                tr.erp_match_detail  = (
                    f'⏱️ انتهت مهلة التحقق بعد {_ERP_MATCH_MAX_ATTEMPTS} محاولة '
                    f'({_ERP_MATCH_MAX_ATTEMPTS // 2} ساعة). '
                    f'المستند {tr.erp_reference} لم يُعثر عليه في SOFTECH بعد.'
                )

            tr.save(update_fields=ERP_MATCH_UPDATE_FIELDS)

            # Chatter entry for any state change
            TransferRequestMessage.log_system(tr, tr.erp_match_detail)

            # Notifications on match/partial/timeout
            if match_status in ('matched', 'partial'):
                _erp_notify(
                    tr,
                    f'تم التحقق من مستند ERP — {tr.request_number}',
                    tr.erp_match_detail,
                    notif_type='transfer_response',
                )
            elif tr.erp_match_status == 'timeout':
                _erp_notify(
                    tr,
                    f'انتهت مهلة التحقق من ERP — {tr.request_number}',
                    tr.erp_match_detail,
                    notif_type='transfer_response',
                )

            checked += 1

        except Exception as exc:
            logger.warning(
                f'_poll_erp_matches: error processing TR {tr.request_number}: {exc}'
            )

    if checked:
        logger.info(f'[erp-match] Polled {checked} pending transfer(s)')


def _erp_notify(transfer_request, title, body, notif_type):
    """Non-fatal notification helper for ERP match events (notifies both branches)."""
    try:
        from apps.notifications.models import Notification

        # Notify supplying branch (the one that processed the ERP doc)
        if transfer_request.supplying_branch:
            Notification.send_to_branch(
                branch=transfer_request.supplying_branch,
                notification_type=notif_type,
                title=title,
                body=body or '',
                transfer_id=transfer_request.id,
                dedup_key=f'{notif_type}_erp_{transfer_request.id}',
                include_admins=True,
            )

        # Notify requesting branch (they want to know it's been processed)
        if transfer_request.requesting_branch:
            Notification.send_to_branch(
                branch=transfer_request.requesting_branch,
                notification_type=notif_type,
                title=title,
                body=body or '',
                transfer_id=transfer_request.id,
                dedup_key=f'{notif_type}_erp_req_{transfer_request.id}',
                include_admins=True,
            )
    except Exception:
        pass


# ── SCHEDULER ─────────────────────────────────────────────────────────────────

_scheduler = None


def _patch_apscheduler_for_python312():
    """
    APScheduler 3.x submits jobs via concurrent.futures.ThreadPoolExecutor.
    On Python 3.12+ / dev autoreload, the underlying pool can be marked
    _shutdown=True while the scheduler keeps ticking (a lingering/zombie worker
    process that didn't fully exit).  executor.submit() then raises:
        RuntimeError: cannot schedule new futures after shutdown

    CRITICAL: do NOT merely swallow this — if _do_submit_job returns normally
    without actually submitting, APScheduler's submit_job still does
    `self._instances[job.id] += 1`, but the job never runs/completes, so the
    counter is never decremented → every future run is skipped forever with
    "maximum number of running instances reached".  (That was the cause of the
    permanent job-skip cascade.)

    Correct fix: detect the dead pool, RECREATE it, and retry the submit once so
    the job actually runs and the instance counter is managed normally.  If the
    retry still fails, re-raise so APScheduler skips the increment (no wedge).
    """
    try:
        from apscheduler.executors.pool import BasePoolExecutor
        _orig = BasePoolExecutor._do_submit_job

        def _safe_submit(self, job, run_times):
            try:
                _orig(self, job, run_times)
            except RuntimeError as exc:
                if 'shutdown' not in str(exc).lower():
                    raise
                pool = getattr(self, '_pool', None)
                if pool is None:
                    raise
                # Recreate the torn-down thread pool, then retry the submit once.
                from concurrent.futures import ThreadPoolExecutor as _TPE
                mw = getattr(pool, '_max_workers', None) or 10
                self._pool = _TPE(max_workers=mw)
                logger.warning('[scheduler] thread pool was shut down — recreated '
                               '(%d workers) and retrying job %s', mw, job.id)
                _orig(self, job, run_times)   # propagate if it still fails → no increment

        BasePoolExecutor._do_submit_job = _safe_submit
        logger.debug('[scheduler] APScheduler pool self-heal patch applied')
    except (ImportError, AttributeError) as exc:
        logger.debug('[scheduler] APScheduler patch skipped: %s', exc)


SCHEDULER_HEARTBEAT_KEY = 'scheduler_heartbeat'


def _write_heartbeat():
    """Persist 'scheduler is alive' timestamp so the API can detect a dead scheduler."""
    try:
        from apps.config.models import SystemSetting
        from django.utils import timezone
        SystemSetting.objects.update_or_create(
            key=SCHEDULER_HEARTBEAT_KEY,
            defaults={
                'value':      timezone.now().isoformat(),
                'value_type': 'string',
                'label':      'نبضة المجدول',
                'category':   'general',
            },
        )
    except Exception as exc:
        logger.debug('[scheduler] heartbeat write failed: %s', exc)
    try:
        from apps.sync.maintenance import alert_failing_lanes, mark_stale_runs
        if mark_stale_runs():
            logger.warning('[scheduler] marked stale sync run(s) as failed')
        alert_failing_lanes()
    except Exception as exc:
        logger.debug('[scheduler] stale-run / failing-lane check failed: %s', exc)
    try:
        from apps.sync import softech_load
        softech_load.flush()   # save SOFTECH load counts at least once a minute
    except Exception as exc:
        logger.debug('[scheduler] softech load flush failed: %s', exc)


MORNING_CHAIN = (
    ('_run_ap_reconciliation_sync', 'A/P–A/R reconciliation mirror'),
    ('_insights_daily', 'daily insight report'),
    ('_run_supply_case_sweep', 'supply follow-up sweep'),
    ('_run_replacement_check', 'replacement daily check'),
)


def _run_morning_chain():
    """P-56: the 07:30 jobs run as ONE chain, in order, instead of on clock offsets
    that assume the previous one finished. Each step is logged as its own SyncLog
    (1 = ok, 0 = failed); a failing step never stops the next one. The same chain runs as
    a catch-up from retention_watch, so it holds an advisory lock: returns None, creating
    no run row, when another chain is already running."""
    from apps.sync.maintenance import MORNING_CHAIN_LOCK_KEY
    from apps.vouchers.coupon_dashboard import pg_lock
    from apps.sync.maintenance import (morning_chain_done_today, morning_chain_steps_done_today,
                                       softech_reachable)
    with pg_lock(MORNING_CHAIN_LOCK_KEY) as got:
        if not got:
            logger.info('[morning_chain] skipped: another morning chain holds the lock')
            return None
        # Checked inside the lock, for the 07:30 job and the catch-up alike: one successful chain
        # per day (the insights step sends WhatsApp), and never while SOFTECH is unreachable,
        # because the steps swallow their errors and an empty run would read as a success.
        if morning_chain_done_today():
            logger.info('[morning_chain] skipped: already succeeded today')
            return None
        if not softech_reachable():
            logger.info('[morning_chain] skipped: no recent successful fast sync (SOFTECH unreachable?)')
            return None
        return _morning_chain_steps(skip=morning_chain_steps_done_today())


def _morning_chain_steps(skip=frozenset()):
    import sys
    run = SyncRun.objects.create(status='running', lane='morning_chain')
    errors = []
    me = sys.modules[__name__]
    for name, label in MORNING_CHAIN:
        if f'chain:{name.lstrip("_")}' in skip:
            logger.info('[morning_chain] %s already done today, skipped', name)
            continue
        ok = 1
        try:
            getattr(me, name)()
        except Exception as exc:
            ok = 0
            errors.append(f'{label}: {exc}')
            logger.exception('[morning_chain] %s failed', name)
        SyncLog.objects.create(sync_run=run, table_name=f'chain:{name.lstrip("_")}', records_processed=ok)
    run.status = 'failed' if errors else 'success'
    run.error_message = '\n'.join(errors)
    run.completed_at = timezone.now()
    run.save()
    return run


def _run_daily_retention():
    try:
        from apps.sync.maintenance import run_daily_retention
        run_daily_retention()
    except Exception as exc:
        logger.error('[APScheduler] daily retention failed: %s', exc)


def _run_retention_watch():
    try:
        from apps.sync.maintenance import retention_watch
        retention_watch()
    except Exception as exc:
        logger.error('[APScheduler] retention watch failed: %s', exc)


def _run_portal_expire_leases():
    """Supplier-portal robot: a basket held past its lease goes to a person (never back to the queue)."""
    try:
        from apps.rpa.portal.queue import expire_leases
        n = expire_leases()
        if n:
            logger.info('[APScheduler] portal leases expired: %s', n)
    except Exception as exc:
        logger.error('[APScheduler] portal lease expiry failed: %s', type(exc).__name__)


def _run_rpa_expire_leases():
    """SOFTECH screen robot: a document held past its lease goes to a person (never back to the queue),
    even when no device is asking for work. Local DB only, no switch needed (it only stops work)."""
    try:
        from apps.rpa.dispatch import sweep_expired_leases
        n = sweep_expired_leases()
        if n:
            logger.info('[APScheduler] rpa leases expired: %s', n)
    except Exception as exc:
        logger.error('[APScheduler] rpa lease expiry failed: %s', type(exc).__name__)


def _run_portal_history_check():
    """Supplier-portal robot: queue an Order History read for stuck baskets that may have ordered."""
    try:
        from apps.rpa.portal.queue import daily_history_check
        n = daily_history_check()
        if n:
            logger.info('[APScheduler] portal Order History reads queued: %s', n)
    except Exception as exc:
        logger.error('[APScheduler] portal history check failed: %s', type(exc).__name__)


def _run_segment_customers():
    """Wrapper for APScheduler — calls segment_customers management command."""
    try:
        from django.core.management import call_command
        call_command('segment_customers', verbosity=0)
        logger.info('[APScheduler] segment_customers completed')
    except Exception as exc:
        logger.error('[APScheduler] segment_customers failed: %s', exc)


def _run_insights(period):
    """Wrapper for APScheduler — generate + WhatsApp-deliver the narrative report (doc 18)."""
    try:
        from django.core.management import call_command
        call_command('generate_insights', period=period, send=True, verbosity=0)
        logger.info('[APScheduler] insights %s report generated', period)
    except Exception as exc:
        logger.error('[APScheduler] insights %s failed: %s', period, exc)


def _insights_daily():
    _run_insights('day')


def _help_training_digest():
    """In-app help: weekly training digest to supervisors (apps/help/digest.py)."""
    try:
        from apps.help import digest
        digest.send_weekly()
    except Exception as exc:
        logger.warning('help_training_digest failed: %s', exc)


def _help_announce_training():
    """In-app help: notify staff about training paths / quizzes changed since the last
    run (repo changes after a deploy, or trainer edits). See apps/help/training.py."""
    try:
        from apps.help import training
        training.announce_changes()
    except Exception as exc:
        logger.warning('help_announce_training failed: %s', exc)


def _insights_weekly():
    _run_insights('week')


def _insights_monthly():
    _run_insights('month')


def _run_inflation_reminder():
    """Monthly nudge (~11th, after CAPMAS publishes) to refresh the external Egypt urban
    inflation figure that grounds the forecast references. Deduped per month."""
    try:
        from datetime import date
        from apps.notifications.models import Notification
        from apps.forecasting import references as R
        refs = R.get() or {}
        asof = refs.get('as_of', '—')
        infl = float(refs.get('inflation_annual', 0)) * 100
        Notification.send_to_admins(
            'system', 'حدّث معدل التضخم للتنبؤ',
            body=(f'راجع أحدث معدل تضخم حضري من CAPMAS وأدخله في القيم المرجعية للتنبؤ '
                  f'(صفحة سيناريوهات التنبؤ). القيمة الحالية {infl:.1f}% محدّثة {asof}.'),
            dedup_key=f'inflation_reminder_{date.today():%Y-%m}')
        logger.info('[APScheduler] inflation reminder sent')
    except Exception as exc:
        logger.error('[APScheduler] inflation reminder failed: %s', exc)


def _run_seasonality_refresh():
    """Seasonality (owner 2026-10-25): once a month has closed, pull it from SOFTECH (SELECT
    only) and recompute the index — checked every 6 h so a machine that was asleep catches
    up (apps/purchasing/seasonality.py)."""
    try:
        from apps.purchasing import seasonality
        run = seasonality.scheduled_tick()
        if run is not None:
            logger.info('[APScheduler] seasonality %s (%s months, %s items)', run.status, run.months_pulled, run.items)
    except Exception as exc:
        logger.error('[APScheduler] seasonality refresh failed: %s', exc)


def _run_procurement_refresh():
    """Keep procurement.PurchaseLine current so the purchasing insight rules aren't stale.
    Catch-up (owner 2026-10-24): checked every 30 min, runs only when the last success is
    older than 20 h and pulls every day since it — a 06:45-only cron was skipped whenever
    the machine was asleep, and purchases froze at 18-10 (apps/procurement/refresh.py)."""
    try:
        from apps.procurement import refresh
        run = refresh.scheduled_tick()
        if run is not None:
            logger.info('[APScheduler] procurement refresh %s (%s days)', run.status, run.period_days)
    except Exception as exc:
        logger.error('[APScheduler] procurement refresh failed: %s', exc)


def _run_kpi_refresh():
    """Catch-up rebuild of the branch + call-center KPI rollups so the KPI board, forecast
    scenarios and sales targets stay fresh. Every 30 min; rebuilds only months whose sales
    changed since their rollup (current month throttled to 2 h) — a closed month picks up
    its last days' late sales, and a sleeping machine catches up on wake
    (apps/forecasting/rollup_refresh.py). Idempotent."""
    try:
        from apps.forecasting import rollup_refresh
        rollup_refresh.scheduled_tick()
    except Exception as exc:
        logger.error('[APScheduler] KPI refresh failed: %s', exc)


def _run_daily_count_job():
    """Small daily counts (Project 2): hand out each pilot branch's lists after the configured hour
    and close yesterday's/today's lists once the branch has closed. No-op unless
    DAILY_COUNT_ENABLED. Reads only; never writes to SOFTECH."""
    try:
        from apps.stockcount.daily.service import run_job
        run_job()
    except Exception as exc:
        logger.error('[APScheduler] daily count job failed: %s', exc)


def _run_purchase_expiry_sync():
    """Incrementally mirror NEW purchase-invoice expiry entries from main suppliers
    into apps.batches.PurchaseExpiryEntry (near-expiry physical audit engine).

    Additive + idempotent: the unique key skips already-mirrored batch lines, so a
    rolling ~4-month window is enough to pick up newly-entered (and slightly
    back-dated) invoices while everything mirrored before is preserved. Runs just
    after the procurement refresh so the main-supplier classification is current.
    The initial 3-year backfill is a one-time `sync_purchase_expiry --years 3`."""
    try:
        import datetime as _d
        from django.core.management import call_command
        frm = (_d.date.today().replace(day=1) - _d.timedelta(days=120)).strftime('%Y-%m')
        call_command('sync_purchase_expiry', date_from=frm, verbosity=0)
        logger.info('[APScheduler] purchase-expiry sync done (from %s)', frm)
    except Exception as exc:
        logger.error('[APScheduler] purchase-expiry sync failed: %s', exc)


def _run_supply_case_sweep():
    """Daily supply follow-up (doc 24 Phase 4): refresh the DemandSignal ledger from its
    sources, then open / refresh / auto-resolve SupplyCases against the latest successful
    demand run. Writes only apps.supply tables (never SOFTECH). Alerts are sent only when
    SUPPLY_CASE_NOTIFY is on — once per case, capped per sweep."""
    try:
        from django.core.management import call_command
        call_command('sweep_supply_cases', verbosity=0)
        logger.info('[APScheduler] supply case sweep done')
    except Exception as exc:
        logger.error('[APScheduler] supply case sweep failed: %s', exc)


def _run_payment_exception_checks():
    """Nightly payment exception checks (duplicate / delayed / wrong branch + anomaly score) over
    the last 7 days of external payments. The command does nothing while the setting
    payments.exception_checks_enabled is off (default). Writes only PaymentException / AbuseFlag."""
    try:
        from django.core.management import call_command
        call_command('run_payment_exception_checks', days=7, verbosity=0)
        logger.info('[APScheduler] payment exception checks done')
    except Exception as exc:
        logger.error('[APScheduler] payment exception checks failed: %s', exc)


def _run_ap_reconciliation_sync():
    """Daily INCREMENTAL A/P–A/R reconciliation mirror sync (doc 23). Rolling
    ~4-month window over all suppliers (idempotent update_or_create picks up new
    and slightly back-dated سداد activity while everything mirrored before is
    preserved) + refreshes SOFTECH balance snapshots at the end. The one-time
    historical load is a separate `backfill_ap_reconciliation --from-year …` run."""
    try:
        import datetime as _d
        from django.core.management import call_command
        frm = (_d.date.today() - _d.timedelta(days=120)).strftime('%Y-%m-%d')
        to = _d.date.today().strftime('%Y-%m-%d')
        call_command('sync_ap_reconciliation', party_type='supplier',
                     date_from=frm, date_to=to, verbosity=0)
        logger.info('[APScheduler] AP-reconciliation sync done (from %s)', frm)
    except Exception as exc:
        logger.error('[APScheduler] AP-reconciliation sync failed: %s', exc)
        return
    # Re-propose matches over the fresh mirror (per-supplier commits; approved /
    # rejected / written decisions are preserved) then re-scan anomalies incl.
    # mis-allocations. Both are PostgreSQL-only — nothing here writes to SOFTECH.
    # fill any new out-of-range invoice stubs + recent return→purchase links first
    try:
        call_command('backfill_ap_invoice_stubs', verbosity=0)
        call_command('sync_ap_return_links', date_from=frm, verbosity=0)
    except Exception as exc:
        logger.error('[APScheduler] AP-reconciliation stubs/return links failed: %s', exc)
    for cmd in ('run_ap_matching', 'scan_ap_anomalies'):
        try:
            call_command(cmd, party_type='supplier', verbosity=0)
            logger.info('[APScheduler] AP-reconciliation %s done', cmd)
        except Exception as exc:
            logger.error('[APScheduler] AP-reconciliation %s failed: %s', cmd, exc)
    # P-42: open supplier invoices → category slices + due dates from the finance-entered terms (PostgreSQL only).
    try:
        from apps.finance.supplier_terms import recompute
        logger.info('[APScheduler] supplier terms recompute: %s slices', recompute())
    except Exception as exc:
        logger.error('[APScheduler] supplier terms recompute failed: %s', exc)
    # P-41: contract receivables — the tracked contract accounts only, one account at a time (SELECT-only). No
    # matching, chains, bindings or anomaly scans on the customer side.
    try:
        from apps.finance.models import ContractReceivableTerms
        if ContractReceivableTerms.objects.filter(is_tracked=True).exists():
            call_command('sync_ap_reconciliation', party_type='customer', contracts=True,
                         date_from=frm, date_to=to, verbosity=0)
            logger.info('[APScheduler] contract receivables sync done (from %s)', frm)
    except Exception as exc:
        logger.error('[APScheduler] contract receivables sync failed: %s', exc)


def _run_expiry_worklists():
    """Weekly per-branch near-expiry worklist → in-app notification to branch
    managers (D4). Resilient per branch; deduped per ISO week."""
    try:
        from django.core.management import call_command
        call_command('send_expiry_worklists', verbosity=0)
        logger.info('[APScheduler] expiry worklists sent')
    except Exception as exc:
        logger.error('[APScheduler] expiry worklists failed: %s', exc)


def _run_return_window_reconcile():
    """P-29: close return-window records from doc 120 lines already in procurement.PurchaseLine.
    Local DB only (the procurement refresh brings the lines); hourly so it follows that refresh."""
    try:
        from apps.batches.return_calendar import reconcile_returns
        out = reconcile_returns()
        if out['lines_used']:
            logger.info('[APScheduler] return-window reconcile: %s', out)
    except Exception as exc:
        logger.error('[APScheduler] return-window reconcile failed: %s', exc)


def _run_near_expiry_outcomes():
    """C04 / P-28: measure what happened to near-expiry lots whose chosen action is due (local mirrors only)."""
    try:
        from apps.batches.near_expiry import evaluate_outcomes
        out = evaluate_outcomes()
        if out['closed']:
            logger.info('[APScheduler] near-expiry outcomes: %s', out)
    except Exception as exc:
        logger.error('[APScheduler] near-expiry outcomes failed: %s', exc)


def _run_delivery_stuck_autoclose():
    """C21: close delivery orders SOFTECH already delivered/cancelled (SOFTECH read-only). Switch
    delivery_stuck_autoclose_enabled is OFF by default — then the run only stores the dry-run list."""
    try:
        from apps.delivery.stuck_close import run
        rec = run()
        logger.info('[APScheduler] delivery stuck-close %s: checked=%s closed=%s cancelled=%s',
                    rec['mode'], rec['checked'], rec['closed'], rec['cancelled'])
    except Exception as exc:
        logger.error('[APScheduler] delivery stuck-close failed: %s', exc)


def _run_qa_fridge_missed():
    """C31: after each fridge-reading due time (12:00 / 20:00 Cairo), alert the branch for every active
    fridge with no reading for that slot (in-app only, once per fridge/day/slot). Local DB only."""
    try:
        from apps.qa.fridge import check_missed
        sent = check_missed()
        if sent:
            logger.info('[APScheduler] fridge missed-reading alerts: %s', sent)
    except Exception as exc:
        logger.error('[APScheduler] fridge missed-reading check failed: %s', exc)


def _run_cash_view_snapshot():
    """P-40: keep this Saturday's 13-week cash view for forecast-vs-actual (local DB only; one per date)."""
    try:
        from django.utils import timezone
        from apps.finance.cash_view import snapshot
        snap = snapshot(timezone.localdate())
        logger.info('[APScheduler] cash view snapshot %s stored', snap.as_of)
    except Exception as exc:
        logger.error('[APScheduler] cash view snapshot failed: %s', exc)


def _run_isr_draft_expiry():
    """P-32: cancel unapproved general ISR drafts older than isr_draft_expiry_days (off at 0). PG only."""
    try:
        from apps.purchasing.isr_guards import expire_drafts
        done = expire_drafts()
        if done:
            logger.info('[APScheduler] ISR draft expiry cancelled %s', done)
    except Exception as exc:
        logger.error('[APScheduler] ISR draft expiry failed: %s', exc)


def _run_dead_stock_snapshot():
    """P-27: build the dead-stock list for the latest successful engine run once (PG only)."""
    try:
        from apps.purchasing.dead_stock import ensure_latest
        snap = ensure_latest()
        if snap is not None:
            logger.info('[APScheduler] dead-stock list built for run %s', snap.run_id)
    except Exception as exc:
        logger.error('[APScheduler] dead-stock list failed: %s', exc)


def _run_ap_review_digest():
    """C15: Sunday 09:00 — open / new / decided A/P exceptions + held matches → finance (in-app)."""
    try:
        from apps.finance.recon_review import weekly_digest
        logger.info('[APScheduler] A/P review digest: %s', weekly_digest())
    except Exception as exc:
        logger.error('[APScheduler] A/P review digest failed: %s', exc)


def _run_return_window_digest():
    """P-29: 1st of the month — supplier window snapshot + one digest to the returns owners."""
    try:
        from apps.batches.return_calendar import monthly_digest
        logger.info('[APScheduler] return-window digest: %s', monthly_digest())
    except Exception as exc:
        logger.error('[APScheduler] return-window digest failed: %s', exc)


def _run_hq_exception_digest():
    """C32: Sunday — the top 10 open items by EGP across the engines to HQ management (in-app, once per
    ISO week). Reads stored engine output only (apps/insights/hq_exceptions.py)."""
    try:
        from apps.insights.hq_exceptions import send_weekly
        logger.info('[APScheduler] HQ exception digest sent=%s', send_weekly())
    except Exception as exc:
        logger.error('[APScheduler] HQ exception digest failed: %s', exc)


def _run_phantom_review_monthly():
    """C30: 1st of the month — last month's new phantom-substitution flags to the owner (in-app, once
    per month). Reads the local flag only (apps/purchasing/phantom_review.py); no stock reduction."""
    try:
        from apps.purchasing.phantom_review import send_monthly
        logger.info('[APScheduler] phantom monthly review sent=%s', send_monthly())
    except Exception as exc:
        logger.error('[APScheduler] phantom monthly review failed: %s', exc)


def _run_receipt_check_daily():
    """P-31: re-check received purchase lines against the sent need sheets (local DB only) and send the
    daily «استلام بدون طلب» digest to purchasing. The refresh also runs the check after every pull."""
    try:
        from apps.procurement.receipt_check import run_check, send_digest
        logger.info('[APScheduler] receipt check: %s, digest sent=%s', run_check(), send_digest())
    except Exception as exc:
        logger.error('[APScheduler] receipt check failed: %s', exc)


def _run_markdown_revert_reminders():
    """Weekly reminder to review reverting stale near-expiry markdowns."""
    try:
        from django.core.management import call_command
        call_command('remind_markdown_reversals', verbosity=0)
        logger.info('[APScheduler] markdown-revert reminders sent')
    except Exception as exc:
        logger.error('[APScheduler] markdown-revert reminders failed: %s', exc)


def _run_stock_expiry_sync():
    """Daily multi-node stkbalexpiry mirror sweep (near-expiry / expired FEFO tabs)."""
    try:
        from django.core.management import call_command
        call_command('sync_stock_expiry', verbosity=0)
        logger.info('[APScheduler] stock-expiry sync done')
    except Exception as exc:
        logger.error('[APScheduler] stock-expiry sync failed: %s', exc)


def _run_pbx_cdr_sync():
    """Calls: copy new rows of the PBX's own CDR (read-only) → pbx.CdrCall linked to PICs,
    then alert if the PBX is taking calls the AMI bridge is not hearing."""
    try:
        from config.issabel import cdr_configured
        if not cdr_configured():
            return
        from apps.pbx import cdr
        run = cdr.sync_cdr()
        logger.info('[APScheduler] CDR sync %s: %s rows, %s calls', run.status, run.fetched, run.stored)
        cdr.notify_bridge_silence()
    except Exception as exc:
        logger.warning('pbx cdr sync failed: %s', exc)
    try:
        # Project 3 (b): missed inbound calls → automatic call-backs (no-op while the flag is off)
        from apps.pbx import missed_callbacks
        if missed_callbacks.enabled():
            logger.info('[APScheduler] missed-call callbacks: %s', missed_callbacks.run())
    except Exception as exc:
        logger.warning('missed-call callbacks failed: %s', exc)


def _run_pbx_cdr_relink():
    """Calls: nightly re-link of every stored call to its PIC (new customers / purchases)."""
    try:
        from apps.pbx import cdr
        logger.info('[APScheduler] CDR relink: %s calls changed', cdr.relink_all())
    except Exception as exc:
        logger.warning('pbx cdr relink failed: %s', exc)


def _run_pic_facts():
    """PIC Analytics: nightly rebuild of PicDayFact (last 7 days) + PicRollup (as of yesterday)."""
    try:
        from django.core.management import call_command
        call_command('build_pic_facts')
    except Exception as exc:
        logger.exception('pic facts build failed: %s', exc)
    try:                                   # background Excel exports: stale -> failed, > 48 h -> deleted
        from apps.pic_analytics.jobs import cleanup
        cleanup()
    except Exception as exc:               # never breaks the facts build above
        logger.exception('pic export job cleanup failed: %s', exc)


def _run_eta_history_backfill():
    """ETA history mirror (doc 36 §history): plan any new windows up to yesterday and move each enabled system's
    backfill one round. Read only towards ETA; never sends."""
    import datetime as _d
    from apps.tax_invoicing import eta_history
    for system in eta_history.enabled_systems():
        for kind in eta_history.KINDS:
            try:
                eta_history.plan_windows(system, kind, eta_history.start_date(kind), _d.date.today() - _d.timedelta(days=1))
                eta_history.step(system, kind)
            except Exception as exc:     # one system's trouble never stops the other
                logger.warning('[APScheduler] ETA history backfill %s/%s: %s', system, kind, exc)


def _run_eta_history_topup():
    from apps.tax_invoicing import eta_history
    for system in eta_history.enabled_systems():
        try:
            eta_history.top_up(system)
        except Exception as exc:
            logger.warning('[APScheduler] ETA history top-up %s: %s', system, exc)


def _run_gpc_ai_suggest():
    """AI GPC brick proposals for uncoded items (batch S2), biggest uncoded value first. Behind
    TAX_GPC_AI_ENABLED; sends item names only, never prices or customers; a person confirms every brick."""
    from apps.tax_invoicing import gpc_ai
    try:
        counts = gpc_ai.run()
        logger.info('[APScheduler] GPC AI suggestions: %s', counts)
    except Exception as exc:
        logger.warning('[APScheduler] GPC AI suggestions: %s', type(exc).__name__)


def _run_egs_sheet_agent_nightly():
    """S5: ask the seal PC's agent for the live Invoicer sheet; with TAX_EGS_SHEET_AGENT_WRITE_ENABLED on, its
    result asks for a write of the latest version (held on hand edits, nothing when it already is the latest)."""
    from apps.tax_invoicing import egs_agent
    try:
        job = egs_agent.nightly()
        logger.info('[APScheduler] EGS sheet agent nightly: %s', job)
    except Exception as exc:
        logger.warning('[APScheduler] EGS sheet agent nightly: %s', type(exc).__name__)


def _run_eta_recon_daily():
    """SOFTECH ↔ ETA receipts reconciliation (doc 36 §history, phase 3): learn device→branch, recompute the last
    35 days, for each system whose ETA history is on. Reads SOFTECH (HQ) and the local ETA copy only."""
    from apps.tax_invoicing import eta_history, eta_recon
    for system in eta_history.enabled_systems():
        try:
            eta_recon.learn_devices(system)
            eta_recon.recent(system)
        except Exception as exc:     # one system's trouble never stops the other
            from core.errors import redact
            logger.warning('[APScheduler] ETA reconciliation %s: %s: %s', system, type(exc).__name__, redact(exc)[:500])


def _run_stock_ledger_sync(days=3):
    """Doc 32: mirror stktrans (all doccodes) from HQ — replaces the last `days` docdate
    days — then run the audit checks. READ-ONLY vs SOFTECH. Off with STOCK_AUDIT_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'STOCK_AUDIT_ENABLED', True):
        return
    try:
        from django.core.management import call_command
        call_command('sync_stock_ledger', days=days, verbosity=0,
                     triggered_by='scheduler' if days <= 3 else 'scheduler-catchup')
        logger.info('[APScheduler] stock-ledger sync done (%s days)', days)
        # F4: monthly stock losses under gross profit (our tables only); a failure never stops the audit checks
        try:
            call_command('refresh_stock_losses', days=days, verbosity=0)
        except Exception as exc:
            logger.error('[APScheduler] stock-loss refresh error: %s', exc)
        # checks run right after the mirror refresh (our tables only)
        from apps.stock_audit.engine import run_stock_audit
        run_stock_audit(triggered_by='scheduler')
    except Exception as exc:
        logger.error('[APScheduler] stock-ledger sync failed: %s', exc)


def _run_attendance_health():
    """HR attendance stage 1: tell the HR head when a machine or the collection agent goes quiet,
    a clock drifts, or a machine's log count falls. Our tables only; no SOFTECH, no machines.
    A no-op while HR_ATTENDANCE_ENABLED is off."""
    try:
        from apps.hr.attendance.health import check_attendance_health
        check_attendance_health()
    except Exception as exc:
        logger.error('[APScheduler] attendance health check failed: %s', exc)


# RD-7: a wide weekly re-read. The 2-day fast lane, the 7-day catch-up and the 3-day ledger window all
# key on docdate, so a back-dated / late-posted / post-edited document, or one SOFTECH deleted afterwards,
# was never corrected. This re-reads WIDE_RESYNC_DAYS and removes mirror invoices SOFTECH no longer has.
WIDE_RESYNC_DAYS = 45
# Refuse to delete when the read looks partial: more than this share of the window's local invoices.
WIDE_RESYNC_MAX_DELETE_SHARE = 0.20


def _run_sales_history_wide_resync(days=WIDE_RESYNC_DAYS):
    """Weekly: re-sync the last `days` days of PurchaseHistory (same bounded window query and upsert as the
    7-day catch-up) and delete local 115/30 invoices in that window that SOFTECH no longer returns.
    The delete only runs after a clean full read that returned rows, and is refused (logged, nothing
    removed) if it would remove more than WIDE_RESYNC_MAX_DELETE_SHARE of the window. READ-ONLY vs SOFTECH.
    A logged no-op while SALES_WIDE_RESYNC_ENABLED is off (default; final review I-4: it deletes mirror rows)."""
    from django.conf import settings as _s
    if not getattr(_s, 'SALES_WIDE_RESYNC_ENABLED', False):
        logger.info('[APScheduler] sales-history wide re-sync skipped: SALES_WIDE_RESYNC_ENABLED is off')
        return
    from .sybase_queries import QUERY_CUSTOMER_SALES_LINES_WINDOW
    today = timezone.localdate()
    start, end = today - _dt.timedelta(days=days), today + _dt.timedelta(days=1)
    sync_run = SyncRun.objects.create(status='running', lane='wide_resync')
    conn = None
    try:
        conn = get_sybase_connection()
        seen = set()
        n = sync_sales(conn, sync_run, query=QUERY_CUSTOMER_SALES_LINES_WINDOW.format(
            start=start.strftime('%Y%m%d'), end=end.strftime('%Y%m%d')), seen_ids=seen)
        removed = prune_deleted_invoices(seen, start, end)
        sync_run.status, sync_run.records_synced = 'success', n
        logger.info('[APScheduler] sales-history wide re-sync done: %s invoices, %s removed (%s → %s)',
                    n, removed, start, end)
    except Exception as exc:
        sync_run.status, sync_run.error_message = 'failed', str(exc)[:500]
        logger.error('[APScheduler] sales-history wide re-sync failed: %s', exc)
    finally:
        sync_run.completed_at = timezone.now()
        sync_run.save()
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def prune_deleted_invoices(seen_ids, start, end):
    """Delete mirror PurchaseHistory rows (doc 115/30, invoice_date in [start, end)) whose id SOFTECH did not
    return in a full read of that window. Guards, per branch: a branch with no row at all in the read is
    never pruned; a branch where more than WIDE_RESYNC_MAX_DELETE_SHARE of its local window would go is
    refused. Returns how many were removed."""
    if not seen_ids:
        return 0                      # an empty read is "unknown", never "everything was deleted"
    from django.db.models import Count
    local = PurchaseHistory.objects.filter(doc_code__in=('115', '30'),
                                           invoice_date__date__gte=start, invoice_date__date__lt=end)
    seen_branches = {sid.split('-', 1)[0] for sid in seen_ids}
    totals = dict(local.values_list('branch__softech_branch_id').annotate(n=Count('id')))
    removed = 0
    for bc, total in totals.items():
        branch_rows = local.filter(branch__softech_branch_id=bc)
        gone = branch_rows.exclude(softech_invoice_id__in=seen_ids)
        n = gone.count()
        if not n:
            continue
        if str(bc) not in seen_branches:
            logger.error('[APScheduler] wide re-sync: branch %s has %s local invoices but none in the read - not pruned', bc, total)
            continue
        if n / total > WIDE_RESYNC_MAX_DELETE_SHARE:
            logger.error('[APScheduler] wide re-sync refused to remove %s of %s invoices of branch %s (> %d%%) - read looks partial',
                         n, total, bc, int(WIDE_RESYNC_MAX_DELETE_SHARE * 100))
            continue
        gone.delete()
        removed += n
        logger.info('[APScheduler] wide re-sync: branch %s removed %s of %s invoices', bc, n, total)
    return removed


def _run_sales_history_catchup(days=7):
    """Re-sync the last `days` docdate days of PurchaseHistory with the bounded window query.
    The fast lane only re-reads today + yesterday, so a day missed while the sync or a branch
    link was down never came back (15 & 22 Oct 2026 lost 1,063 documents). Idempotent upsert;
    also re-links invoices whose PIC customer was imported after the sale. READ-ONLY vs SOFTECH."""
    from .sybase_queries import QUERY_CUSTOMER_SALES_LINES_WINDOW
    today = timezone.localdate()
    start, end = today - _dt.timedelta(days=days), today + _dt.timedelta(days=1)
    sync_run = SyncRun.objects.create(status='running')
    conn = None
    try:
        conn = get_sybase_connection()
        n = sync_sales(conn, sync_run, query=QUERY_CUSTOMER_SALES_LINES_WINDOW.format(
            start=start.strftime('%Y%m%d'), end=end.strftime('%Y%m%d')))
        sync_run.status, sync_run.records_synced = 'success', n
        logger.info('[APScheduler] sales-history catch-up done: %s invoices (%s → %s)', n, start, end)
    except Exception as exc:
        sync_run.status, sync_run.error_message = 'failed', str(exc)[:500]
        logger.error('[APScheduler] sales-history catch-up failed: %s', exc)
    finally:
        sync_run.completed_at = timezone.now()
        sync_run.save()
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _run_followups_nightly():
    """C09: daily follow-up pipeline — ERP auto-close, stale → missed, generate the newly due refill
    tasks (apps/followups/nightly.py; advisory lock; FOLLOWUPS_NIGHTLY_ENABLED, default off). Local DB only."""
    try:
        from apps.followups.nightly import run
        logger.info('[APScheduler] followups nightly: %s', run())
    except Exception as exc:
        logger.error('[APScheduler] followups nightly failed: %s', exc)


def _run_refill_reminders():
    """Daily WhatsApp refill reminders (template `refill_reminder`). Sends only when
    REFILL_REMINDER_SEND_ENABLED is on; otherwise counts what it would send."""
    try:
        from apps.followups.refill_reminders import run
        logger.info('[APScheduler] refill reminders: %s', run())
    except Exception as exc:
        logger.error('[APScheduler] refill reminders failed: %s', exc)


def _run_replacement_check():
    """Daily بدل الروشتة check (READ-ONLY vs SOFTECH), after the A/P mirror refresh: attach the
    purchases staff posted natively and linked to live cases, then rebuild the recent window so
    vouchers, product receipts and amounts are verified against SOFTECH. Off with
    REPLACEMENT_DAILY_CHECK_ENABLED=False; window REPLACEMENT_DAILY_CHECK_DAYS (default 60)."""
    from django.conf import settings as _s
    if not getattr(_s, 'REPLACEMENT_DAILY_CHECK_ENABLED', True):
        return
    try:
        import datetime as _d
        from apps.replacement import reconstruct as R
        days = int(getattr(_s, 'REPLACEMENT_DAILY_CHECK_DAYS', 60))
        r = R.run(date_from=_d.date.today() - _d.timedelta(days=days), triggered_by='scheduler')
        logger.info('[APScheduler] replacement check done: %s', r.counts)
    except Exception as exc:
        logger.error('[APScheduler] replacement check failed: %s', exc)


def _run_customer_status_drift():
    """Daily READ-ONLY HQ vs branch-node check of customers' SOFTECH status / lock / points flags
    (B7). Notifies admin + supervisor while HQ-restricted customers are still active on a branch.
    Off with CUSTOMER_STATUS_DRIFT_CHECK_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'CUSTOMER_STATUS_DRIFT_CHECK_ENABLED', True):
        return
    try:
        from apps.customers import status_drift as SD
        r = SD.scan_locked()
        if r is not None:
            logger.info('[APScheduler] customer status drift: open=%s risk=%s notified=%s',
                        r['open'], r['open_risk'], SD.notify(r))
    except Exception as exc:
        logger.error('[APScheduler] customer status drift failed: %s', exc)


def _run_message_delivery_check():
    """Daily READ-ONLY delivery checker: yesterday's voucher OTPs and portal login links that failed, got no
    receipt, or were never handed to WhatsApp, plus whether Meta's receipts reach our webhook at all
    (apps/whatsapp/delivery.py). Notifies the coupon digest roles only when something did not arrive.
    Off with MESSAGE_DELIVERY_CHECK_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'MESSAGE_DELIVERY_CHECK_ENABLED', True):
        return
    try:
        from apps.whatsapp import delivery
        rep = delivery.report()
        logger.info('[APScheduler] message delivery: total=%s problems=%s silent=%s notified=%s',
                    rep['total'], len(rep['problems']), rep['webhook_silent'], delivery.notify(rep))
    except Exception as exc:
        logger.error('[APScheduler] message delivery check failed: %s', exc)


def _run_gamification(close_day=False):
    """Gamification (recognition only): award points for recorded work. Every 30 min scores
    today; nightly also closes yesterday (penalties for what was left behind, clean day,
    streak). Reads our own tables only — never SOFTECH. Off with GAMIFICATION_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'GAMIFICATION_ENABLED', True):
        return
    try:
        from apps.gamification import engine as G
        r = G.run(days=1 if close_day else 0, finalize=close_day)
        logger.info('[APScheduler] gamification%s: %s', ' day-close' if close_day else '', r)
    except Exception as exc:
        logger.error('[APScheduler] gamification failed: %s', exc)


def _run_gamification_champions():
    """1st of the month: crown last month's champions (بطل الشهر) — branch #1 per role,
    network top 3 per role, branch of the month; bonus points + pinned announcement.
    Idempotent (a month is crowned once). Off with GAMIFICATION_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'GAMIFICATION_ENABLED', True):
        return
    try:
        from apps.gamification import champions as C
        cm, created = C.crown(C.previous_month())
        logger.info('[APScheduler] gamification champions %s: %s (new=%s)',
                    cm.month, cm.summary, created)
    except Exception as exc:
        logger.error('[APScheduler] gamification champions failed: %s', exc)


def _run_merge_candidates():
    """Weekly READ-ONLY rebuild of the B7 duplicate customer-code merge queue (writes only our rows).
    Off with CUSTOMER_MERGE_QUEUE_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'CUSTOMER_MERGE_QUEUE_ENABLED', True):
        return
    try:
        from apps.customers import duplicates as DUP
        logger.info('[APScheduler] merge candidates: %s', DUP.rebuild_locked())
    except Exception as exc:
        logger.error('[APScheduler] merge candidates failed: %s', exc)


def _run_coupon_lifecycle_sync():
    """Daily gift-coupon mirror (READ-ONLY from SOFTECH) + yesterday's misuse digest
    (lines without a serial, reused serials, customers over their issued coupons) as an
    in-app notification to COUPON_DIGEST_ROLES. Off with COUPON_DAILY_SYNC_ENABLED=False."""
    from django.conf import settings as _s
    if not getattr(_s, 'COUPON_DAILY_SYNC_ENABLED', True):
        return
    try:
        from django.core.management import call_command
        call_command('sync_coupon_lifecycle', notify=True, verbosity=0)
        logger.info('[APScheduler] coupon lifecycle sync + digest done')
    except Exception as exc:
        logger.error('[APScheduler] coupon lifecycle sync failed: %s', exc)


def _run_item_suppliers_sync():
    """Nightly itemssuppliers mirror — supplier codes / "supplier carries it" offline."""
    try:
        from django.core.management import call_command
        call_command('sync_item_suppliers', verbosity=0)
        logger.info('[APScheduler] itemssuppliers mirror done')
    except Exception as exc:
        logger.error('[APScheduler] itemssuppliers mirror failed: %s', exc)


def _run_pos_cancel_sync():
    """Nightly multi-node pos_cancel → PosCancelDaily rollup (lost-sale / «المبيعات غير المخزنة»
    trends + demand/procurement feed). Read-only against SOFTECH; refreshes the last 30 days."""
    try:
        from django.core.management import call_command
        call_command('sync_pos_cancel', days=30, verbosity=0)
        logger.info('[APScheduler] pos_cancel sync done')
    except Exception as exc:
        logger.error('[APScheduler] pos_cancel sync failed: %s', exc)


def _run_missed_sales():
    """Project 3: our POS carts' unsold items for a known customer → reservation SUGGESTIONS
    (Postgres only; a person confirms each one). No-op while MISSED_SALES_ENABLED is off."""
    try:
        from apps.pos_orders.missed_sales import detect_missed_sales, enabled
        if not enabled():
            return
        logger.info('[APScheduler] missed sales: %s', detect_missed_sales())
    except Exception as exc:
        logger.error('[APScheduler] missed sales failed: %s', exc)


def _run_pos_cancel_write():
    """Every few hours: batch-write OUR POS item-selection telemetry INTO SOFTECH pos_cancel.
    No-op (dry-run) unless POS_CANCEL_WRITE_ENABLED; idempotent (claim-before-write)."""
    try:
        from apps.pos_orders.pos_cancel_writer import write_pos_cancel_batch, write_enabled
        if not write_enabled():
            return                      # flag OFF → do nothing on the schedule
        s = write_pos_cancel_batch()    # dry_run resolves to False when the flag is ON
        logger.info('[APScheduler] pos_cancel write: written=%s skipped_sold=%s',
                    s.get('written'), s.get('skipped_sold'))
    except Exception as exc:
        logger.error('[APScheduler] pos_cancel write failed: %s', exc)


def _run_demand_engine_scheduled():
    """Scheduled QUICK demand-engine run (same as the dashboard «▶ تشغيل»), on the
    days in DEMAND_ENGINE_SCHEDULE_DAYS. Gated by DEMAND_ENGINE_SCHEDULE_ENABLED.
    Its rates still need a human to approve/execute in /supply; the coverage top-up
    job picks the new run up automatically within 30 minutes."""
    try:
        from django.conf import settings as _s
        if not writer_allowed('DEMAND_ENGINE_SCHEDULE_ENABLED'):
            return
        from apps.purchasing.models import DemandCalculationRun
        if DemandCalculationRun.objects.filter(status='running').exists():
            logger.warning('[APScheduler] scheduled engine run skipped — a run is already in progress')
            return
        from apps.purchasing.engine import DemandEngine
        run = DemandEngine().run(full_backfill=False)
        logger.info('[APScheduler] scheduled engine run %s finished: %s',
                    getattr(run, 'id', None), getattr(run, 'status', None))
    except Exception as exc:
        logger.error('[APScheduler] scheduled engine run failed: %s', exc)


def _run_phone_alerts_tick():
    """Phone alerts: remind / escalate / expire (every minute)."""
    try:
        from apps.notifications.phone_alerts.jobs import tick
        tick()
    except Exception:
        logger.exception('phone_alerts_tick failed')


def _run_morning_brief():
    """09:00 Cairo: WhatsApp morning brief to each branch's managers + shared mobile (read-only)."""
    try:
        from apps.insights import brief
        n = brief.send_all()
        logger.info('[APScheduler] morning brief sent to %s phone(s)', n)
    except Exception:
        logger.exception('morning_brief failed')


def _run_coverage_topup():
    """Every 30 min: if a new engine run finished and hasn't been topped up yet, give
    items with no coverage the default and refresh stale maxes on the branch servers.
    No-op unless COVERAGE_WRITER_ENABLED + COVERAGE_AUTO_TOPUP_ENABLED. Idempotent —
    only writes what differs; never changes a coverage set on purpose."""
    try:
        from apps.purchasing import coverage_writer as cw
        if not (cw.coverage_writer_enabled() and cw.topup_settings()['enabled']):
            return
        run = cw._latest_run()
        if run is None or not cw.topup_due(run):
            return
        res = cw.topup_coverage(run=run, dry_run=False)
        cw.persist_topup(res, trigger='schedule')
        t = res['totals']
        logger.info('[APScheduler] coverage top-up run=%s %s: fill=%s refresh=%s verified=%s '
                    'not_confirmed=%s unreachable=%s', run.id, res['status'], t['fill'],
                    t['refresh'], t['verified'], t['not_confirmed'], t['unreachable'])
    except Exception as exc:
        logger.error('[APScheduler] coverage top-up failed: %s', exc)


def _send_followup_reminders():
    """Fire reminder notifications for FollowUpTask records whose reminder_at has passed."""
    try:
        from apps.followups.models import FollowUpTask
        from apps.notifications.models import Notification
        now = timezone.now()
        due = list(
            FollowUpTask.objects.filter(
                reminder_at__lte=now,
                reminder_sent=False,
                status__in=('pending', 'called'),
            ).select_related('assigned_to__user', 'customer', 'item')
        )
        for task in due:
            if task.assigned_to:
                Notification.send_to_user(
                    staff             = task.assigned_to,
                    notification_type = 'follow_up_due',
                    title             = f'⏰ تذكير متابعة: {task.customer.name if task.customer else "—"}',
                    body              = f'{task.item.name if task.item else "مهمة مخصصة"} — استحقاق {task.due_date}',
                    dedup_key         = f'fu_reminder_{task.pk}',
                )
        if due:
            FollowUpTask.objects.filter(pk__in=[t.pk for t in due]).update(reminder_sent=True)
            logger.info('[APScheduler] followup_reminders: sent %d reminders', len(due))
    except Exception as exc:
        logger.error('[APScheduler] followup_reminders failed: %s', exc)


def _process_reminders_and_snoozes():
    """Every minute: un-snooze due notifications (re-alarm) + fire due personal reminders."""
    try:
        from apps.notifications.models import Notification, PersonalReminder
        now = timezone.now()
        # 1) Un-snooze: clear snoozed_until and re-push so the bell re-alarms.
        due = list(Notification.objects.filter(snoozed_until__lte=now)[:1000])
        for n in due:
            n.snoozed_until = None
            n.save(update_fields=['snoozed_until'])
            try:
                n.push_realtime()   # new_notification path → re-alarm on the client
            except Exception:
                pass
        # 2) Fire due personal reminders (PersonalReminder.fire is idempotent).
        fired = 0
        for r in PersonalReminder.objects.filter(is_fired=False, remind_at__lte=now)[:1000]:
            try:
                r.fire()
                fired += 1
            except Exception:
                logger.exception('[scheduler] reminder fire failed: %s', r.pk)
        if due or fired:
            logger.info('[scheduler] reminders/snooze: unsnoozed=%d reminders_fired=%d',
                        len(due), fired)
    except Exception as exc:
        logger.warning('reminders/snooze worker failed (non-fatal): %s', exc)


def _demand_recovery_escalation():
    """Hourly: escalate stale back-in-stock recovery opportunities to supervisors."""
    try:
        from apps.demand.service import escalate_stale_recoveries
        n = escalate_stale_recoveries()
        if n:
            logger.info('[scheduler] demand recovery escalation: %d escalated', n)
    except Exception as exc:
        logger.warning('demand recovery escalation failed (non-fatal): %s', exc)


def _demand_sla_escalation():
    """Hourly: escalate demand-intake SLA breaches (unassigned/stalled) — TD-C003."""
    try:
        from apps.demand.service import escalate_breached_demand_sla
        n = escalate_breached_demand_sla()
        if n:
            logger.info('[scheduler] demand SLA escalation: %d escalated', n)
    except Exception as exc:
        logger.warning('demand SLA escalation failed (non-fatal): %s', exc)


def _auto_expire_reservations():
    """
    Nightly job (03:00 Cairo) — expires stale reservations.
    Threshold is read from SystemSetting 'reservation_expiry_days' (default: 30).
    Only affects pending / available / contacted — confirmed are left alone.
    """
    try:
        from apps.reservations.models import Reservation, ReservationStatusLog, ReservationActivity
        from apps.config.models import SystemSetting

        try:
            days = SystemSetting.objects.get(key='reservation_expiry_days').typed_value() or 30
        except SystemSetting.DoesNotExist:
            days = 30
        days = max(1, int(days))

        cutoff = timezone.now() - _dt.timedelta(days=days)
        stale = list(
            Reservation.objects.filter(
                status__in=['pending', 'available', 'contacted'],
                created_at__lt=cutoff,
            ).select_related('branch')[:300]
        )

        if not stale:
            return

        stale_ids = [r.pk for r in stale]

        # Bulk status + log + chatter
        status_logs = []
        activities = []
        for r in stale:
            status_logs.append(ReservationStatusLog(
                reservation_id=r.pk,
                old_status=r.status,
                new_status='expired',
                note=f'انتهت مدة الحجز تلقائياً بعد {days} يوماً',
            ))
            activities.append(ReservationActivity(
                reservation_id=r.pk,
                activity_type='status_changed',
                message=f'⏰ انتهت صلاحية الحجز تلقائياً بعد {days} يوماً دون إتمام',
            ))

        ReservationStatusLog.objects.bulk_create(status_logs, batch_size=200)
        ReservationActivity.objects.bulk_create(activities, batch_size=200)
        Reservation.objects.filter(pk__in=stale_ids).update(
            status='expired',
            updated_at=timezone.now(),
        )

        logger.info(f'[auto-expire] Expired {len(stale_ids)} stale reservations (>{days} days old)')

        # Notify admins + call center once with a summary
        try:
            from apps.notifications.models import Notification
            Notification.send_to_call_center(
                notification_type='reservation_status',
                title=f'⏰ انتهت صلاحية {len(stale_ids)} حجز تلقائياً',
                body=f'تم إنهاء {len(stale_ids)} حجز لم يُكتمل خلال {days} يوماً.',
                dedup_key=f'auto_expire_{timezone.localdate()}',
            )
        except Exception:
            pass

    except Exception as exc:
        logger.error('[auto-expire] Failed: %s', exc, exc_info=True)


def _delivery_sla_alerts():
    """
    F8 — SLA Alert job (every 15 minutes).
    Scans active delivery orders for SLA breaches and notifies delivery managers.
    Thresholds read from SystemSetting:
      delivery_sla_unassigned_mins  (default 20)
      delivery_sla_preparing_mins   (default 30)
      delivery_sla_dispatch_mins    (default 90)
    """
    try:
        from apps.delivery.models import DeliveryOrder
        from apps.notifications.models import Notification
        from apps.config.models import SystemSetting
        from apps.users.models import StaffProfile

        now = timezone.now()

        def _setting(key, default):
            try:
                return int(SystemSetting.objects.get(key=key).value or default)
            except SystemSetting.DoesNotExist:
                return default

        mins_unassigned = _setting('delivery_sla_unassigned_mins', 20)
        mins_preparing  = _setting('delivery_sla_preparing_mins',  30)
        mins_dispatch   = _setting('delivery_sla_dispatch_mins',   90)
        # Upper age bound: an order breaching SLA for longer than this is stale/
        # abandoned data (e.g. never-closed historical orders), not an actionable
        # alert. Without this floor, every ancient open order re-alerts on every
        # 15-min run forever. Set very high to effectively disable the cap.
        max_age_hours = _setting('delivery_sla_max_age_hours', 48)
        age_floor = now - _dt.timedelta(hours=max_age_hours)

        alerted = 0

        # 1. Unassigned too long (created/pending_review but no driver)
        stuck_unassigned = DeliveryOrder.objects.filter(
            status__in=[DeliveryOrder.STATUS_CREATED, DeliveryOrder.STATUS_PENDING_REVIEW],
            assigned_driver__isnull=True,
            ordered_at__lt=now - _dt.timedelta(minutes=mins_unassigned),
            ordered_at__gte=age_floor,
        ).select_related('branch')

        for order in stuck_unassigned:
            age = int((now - order.ordered_at).total_seconds() // 60)
            Notification.send_to_roles(
                roles=['delivery', 'admin'],
                notification_type='delivery_sla_alert',
                title=f'⏰ طلب بدون سائق منذ {age} دقيقة',
                body=(
                    f'الطلب {order.order_number} — {order.customer_name}\n'
                    f'الفرع: {order.branch.display_name if order.branch else "—"}\n'
                    f'القيمة: {order.total_value} ج.م'
                ),
                dedup_key=f'sla_unassigned_{order.id}_{now.strftime("%Y%m%d%H")}',
                dedup_once=True,
            )
            alerted += 1

        # 2. In "ready" state too long without dispatch
        stuck_ready = DeliveryOrder.objects.filter(
            status__in=[DeliveryOrder.STATUS_READY, DeliveryOrder.STATUS_ASSIGNED, DeliveryOrder.STATUS_DRIVER_ACCEPTED],
            ordered_at__lt=now - _dt.timedelta(minutes=mins_preparing),
            ordered_at__gte=age_floor,
        ).select_related('branch')

        for order in stuck_ready:
            age = int((now - order.ordered_at).total_seconds() // 60)
            Notification.send_to_roles(
                roles=['delivery', 'admin'],
                notification_type='delivery_sla_alert',
                title=f'⏰ طلب لم يخرج للتوصيل منذ {age} دقيقة',
                body=(
                    f'الطلب {order.order_number} — {order.customer_name}\n'
                    f'الحالة: {order.get_status_display()}\n'
                    f'السائق: {order.assigned_driver.full_name if order.assigned_driver else "غير محدد"}'
                ),
                dedup_key=f'sla_ready_{order.id}_{now.strftime("%Y%m%d%H")}',
                dedup_once=True,
            )
            alerted += 1

        # 3. Out for delivery too long without confirmation
        stuck_dispatch = DeliveryOrder.objects.filter(
            status=DeliveryOrder.STATUS_OUT,
            dispatched_at__lt=now - _dt.timedelta(minutes=mins_dispatch),
            dispatched_at__isnull=False,
            dispatched_at__gte=age_floor,
        ).select_related('branch', 'assigned_driver')

        for order in stuck_dispatch:
            age = int((now - order.dispatched_at).total_seconds() // 60)
            Notification.send_to_roles(
                roles=['delivery', 'admin'],
                notification_type='delivery_sla_alert',
                title=f'⏰ سائق في الطريق منذ {age} دقيقة بدون تأكيد',
                body=(
                    f'الطلب {order.order_number} — {order.customer_name}\n'
                    f'السائق: {order.assigned_driver.full_name if order.assigned_driver else "—"}\n'
                    f'📞 {order.customer_phone}'
                ),
                dedup_key=f'sla_dispatch_{order.id}_{now.strftime("%Y%m%d%H")}',
                dedup_once=True,
            )
            alerted += 1

        if alerted:
            logger.info(f'[delivery-sla] Sent {alerted} SLA alerts')
    except Exception as exc:
        logger.error('[delivery-sla] Failed: %s', exc)


def _sync_in_transit_transfers():
    """
    Transit Sync — every 15 minutes.
    Scans SOFTECH for new/updated doccode='125' inter-branch transfers and
    refreshes the InTransitTransfer local cache. Fires overdue alerts.
    """
    try:
        from django.core.management import call_command
        call_command('sync_in_transit', verbosity=0)
        logger.info('[APScheduler] sync_in_transit completed')
    except Exception as exc:
        logger.error('[APScheduler] sync_in_transit failed: %s', exc)


def _check_transfer_sla():
    """
    B3 — Transfer SLA enforcement (every hour).
    Notifies admin/purchasing when a pending transfer has not been reviewed
    within transfer_sla_hours (default 24 h) of submission.
    """
    try:
        from django.core.management import call_command
        call_command('check_transfer_sla', verbosity=0)
        logger.info('[APScheduler] check_transfer_sla completed')
    except Exception as exc:
        logger.error('[APScheduler] check_transfer_sla failed: %s', exc)


def _delivery_csat_sender():
    """
    F14 — CSAT WhatsApp sender (every 30 minutes).
    Sends a satisfaction survey WhatsApp message for delivered orders
    after the configured delay (delivery_csat_delay_mins).
    """
    try:
        from apps.delivery.models import DeliveryOrder, DeliveryCSAT
        from apps.config.models import SystemSetting

        try:
            enabled = SystemSetting.objects.get(key='delivery_csat_enabled').value.lower() in ('true', '1', 'yes')
        except SystemSetting.DoesNotExist:
            enabled = True

        if not enabled:
            return

        try:
            delay_mins = int(SystemSetting.objects.get(key='delivery_csat_delay_mins').value or 30)
        except SystemSetting.DoesNotExist:
            delay_mins = 30

        try:
            pharmacy = SystemSetting.objects.get(key='delivery_pharmacy_name').value or 'صيدليات الرزيقي'
        except SystemSetting.DoesNotExist:
            pharmacy = 'صيدليات الرزيقي'

        cutoff = timezone.now() - _dt.timedelta(minutes=delay_mins)

        # Find delivered orders not yet sent a CSAT request
        candidates = DeliveryOrder.objects.filter(
            status=DeliveryOrder.STATUS_DELIVERED,
            delivered_at__isnull=False,
            delivered_at__lt=cutoff,
            delivered_at__gte=timezone.now() - _dt.timedelta(hours=48),  # don't spam old orders
        ).exclude(
            csat__wa_sent=True
        ).select_related('customer')[:50]  # cap per run

        sent = 0
        for order in candidates:
            phone = order.customer_phone or order.customer_phone_alt
            if not phone:
                continue

            # Normalise phone
            clean = phone.strip().replace(' ', '').replace('-', '').replace('+', '')
            if clean.startswith('0'):
                clean = '20' + clean[1:]
            elif not clean.startswith('20'):
                clean = '20' + clean

            import urllib.parse
            msg = (
                f'عزيزنا العميل 😊\n'
                f'شكراً لتعاملكم مع {pharmacy}\n'
                f'طلبكم رقم {order.order_number} تم تسليمه بنجاح ✅\n\n'
                f'كيف تقيّم تجربة التوصيل؟\n'
                f'1⭐ ضعيف  |  3⭐ جيد  |  5⭐ ممتاز\n\n'
                f'أرسل رقمك (1-5) وسنسعد بتحسين خدمتنا 💊'
            )

            DeliveryCSAT.objects.update_or_create(
                order=order,
                defaults={
                    'wa_sent':    True,
                    'wa_sent_at': timezone.now(),
                    'channel':    'whatsapp',
                },
            )
            # Note: actual WhatsApp sending would use the WhatsApp Business API.
            # For now, we mark wa_sent=True and log the URL for staff to send manually.
            wa_url = f'https://wa.me/{clean}?text={urllib.parse.quote(msg)}'
            logger.info(f'[csat] CSAT queued for order {order.order_number}: {wa_url}')
            sent += 1

        if sent:
            logger.info(f'[csat] {sent} CSAT messages queued')
    except Exception as exc:
        logger.error('[csat] Failed: %s', exc)


def _sync_crm_delivery_orders():
    """
    APScheduler job — incremental poll of piccrmorders every 5 minutes.
    Delegates to the sync_crm_orders management command (incremental, 10-min window).
    Non-fatal: errors are logged but never crash the scheduler.
    """
    try:
        from django.core.management import call_command
        call_command('sync_crm_orders', minutes=10, verbosity=0)
        logger.info('[APScheduler] crm_delivery_sync completed')
    except Exception as exc:
        logger.error('[APScheduler] crm_delivery_sync failed: %s', exc)


def _reconcile_pos_orders():
    """
    APScheduler job — reconcile pushed Indirect-POS orders vs the branch DBs every
    5 minutes (read-only settlement detection). Delegates to reconcile_pos_orders.
    Non-fatal: errors are logged but never crash the scheduler.
    """
    try:
        from django.core.management import call_command
        call_command('reconcile_pos_orders', verbosity=0)
        logger.info('[APScheduler] pos_orders_reconcile completed')
    except Exception as exc:
        logger.error('[APScheduler] pos_orders_reconcile failed: %s', exc)


def _flush_pos_orders():
    """
    APScheduler job — retry POS orders queued while the branch/SOFTECH was unreachable.
    Idempotent + serial-allocated-at-write, so retries can never duplicate a document.
    No-op unless POS_WRITER_ENABLED. Non-fatal.
    """
    try:
        from django.core.management import call_command
        call_command('flush_pos_orders', verbosity=0)
        logger.info('[APScheduler] pos_orders_flush completed')
    except Exception as exc:
        logger.error('[APScheduler] pos_orders_flush failed: %s', exc)


def _sync_insurance_cache():
    """Daily insurance cache sync — motalba + companiesitems last-90-days mirror."""
    try:
        from apps.insurance.sync import sync_insurance_cache
        result = sync_insurance_cache()
        logger.info('[APScheduler] insurance_cache_sync: %s', result)
    except Exception as exc:
        logger.error('[APScheduler] insurance_cache_sync failed: %s', exc)


def _run_replication_audit(full_catalog=False):
    """
    Replication audit + policy-driven auto-repair.
      full_catalog=False → daily window scan (policy.daily_window_days).
      full_catalog=True  → weekly deep scan of EVERY active item (#6).
    Auto-repair only runs when policy.auto_repair_enabled, capped at
    policy.max_items_per_run (#5).
    """
    try:
        from apps.discount_approvals.replication import scan_recent, force_replication
        from apps.discount_approvals.models import ReplicationGap, ReplicationPolicy
        from apps.discount_approvals.notify import notify_admins_replication_gaps

        pol = ReplicationPolicy.get()
        if full_catalog and not pol.weekly_full_audit:
            return
        days = None if full_catalog else pol.daily_window_days
        scan = scan_recent(days=days, persist=True, is_scheduled=True)
        notify_admins_replication_gaps(scan)
        logger.info('[APScheduler] replication_audit(full=%s) scan #%s gaps=%s down=%s',
                    full_catalog, scan.pk, scan.items_with_gaps, scan.branches_down)

        from django.conf import settings as _s
        if not writer_allowed('REPLICATION_REPAIR_ENABLED'):
            logger.info('[APScheduler] replication_audit: auto-repair skipped '
                        '(REPLICATION_REPAIR_ENABLED=False)')
        elif pol.auto_repair_enabled and scan.items_with_gaps:
            codes = sorted(set(
                ReplicationGap.objects.filter(scan=scan)
                .exclude(status=ReplicationGap.STATUS_REPAIRED)
                .values_list('item_softech_id', flat=True)
            ))[:pol.max_items_per_run]   # safety cap
            for code in codes:
                force_replication(code, mode='restamp')
            logger.info('[APScheduler] replication_audit re-queued %s items (cap=%s)',
                        len(codes), pol.max_items_per_run)
        elif scan.items_with_gaps:
            logger.info('[APScheduler] replication_audit: auto-repair OFF — alert only')
    except Exception as exc:
        logger.error('[APScheduler] replication_audit failed: %s', exc)


def _run_replication_full_audit():
    """Weekly full-catalog drift audit (#6)."""
    _run_replication_audit(full_catalog=True)


# ── New-module scheduled jobs ─────────────────────────────────────────────────

def _near_expiry_scan():
    """
    Daily at 06:00 Cairo — scan all StockBatch records for near-expiry thresholds
    and create NearExpiryAlert rows. Also marks truly-expired batches.
    Non-fatal: errors logged, scheduler continues.
    """
    try:
        from apps.batches.service import BatchService
        result = BatchService.scan_near_expiry()
        logger.info('[APScheduler] near_expiry_scan: expired=%s alerts_created=%s',
                    result.get('expired', 0), result.get('alerts_created', 0))
    except Exception as exc:
        logger.error('[APScheduler] near_expiry_scan failed: %s', exc)


def _escalate_overdue_approvals():
    """
    Every hour — escalate approval steps that have exceeded their SLA deadline.
    Sends notifications to the next eligible approvers and logs an escalation record.
    Non-fatal.
    """
    try:
        from apps.approvals.service import ApprovalService
        count = ApprovalService.escalate_overdue_steps()
        if count:
            logger.info('[APScheduler] escalate_overdue_approvals: %d steps escalated', count)
    except Exception as exc:
        logger.error('[APScheduler] escalate_overdue_approvals failed: %s', exc)


def _escalate_breached_cases():
    """Every hour — customer cases past their SLA deadline → escalated + notify. Non-fatal."""
    try:
        from apps.callcenter.sla import backfill_missing_sla, escalate_breached_cases
        backfilled = backfill_missing_sla()
        count = escalate_breached_cases()
        if count or backfilled:
            logger.info('[APScheduler] escalate_breached_cases: %d escalated, %d backfilled',
                        count, backfilled)
    except Exception as exc:
        logger.error('[APScheduler] escalate_breached_cases failed: %s', exc)


def _whisper_tick():
    """Every 15 min — launch the nightly Whisper runner (own process) when in its window."""
    try:
        from apps.callcenter.whisper import maybe_launch_runner
        maybe_launch_runner()
    except Exception as exc:
        logger.error('[APScheduler] whisper tick failed: %s', exc)


def _run_forecast_job():
    """
    Daily at 02:30 Cairo (after customer segmentation, before near-expiry scan).
    Runs the full ForecastService across all items × branches.
    Writes forecast fields into ItemDemandMetrics.
    Non-fatal.
    """
    try:
        from apps.forecasting.service import ForecastService
        result = ForecastService.run_forecast()
        logger.info('[APScheduler] run_forecast: items_processed=%s errors=%s run_id=%s',
                    result.get('items_processed', 0),
                    result.get('errors', 0),
                    result.get('run_id'))
    except Exception as exc:
        logger.error('[APScheduler] run_forecast failed: %s', exc)


def _sync_softech_points_balances():
    """
    Pull SOFTECH PIC points balances into LoyaltyAccount.softech_points_balance.
    Runs after every full sync cycle (replaces _award_loyalty_points_for_recent_purchases
    which was disabled to prevent double-counting with SOFTECH's own POS logic).
    """
    from apps.loyalty.pic_bridge import sync_all_softech_balances
    updated = sync_all_softech_balances()
    if updated:
        logger.info('softech_points_sync: updated %d accounts', updated)


def _models_sum(field):
    from django.db.models import Sum
    return Sum(field)


def _drain_wa_queue():
    try:
        from apps.campaigns.dispatcher import drain_queue
        drain_queue()
    except Exception as exc:
        logger.error('[APScheduler] _drain_wa_queue failed: %s', exc)


def start_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        return

    # Suppress APScheduler "cannot schedule new futures after shutdown" on Py 3.12+
    _patch_apscheduler_for_python312()

    from django.conf import settings as _dj_settings
    _fast_min = int(getattr(_dj_settings, 'SYNC_FAST_MINUTES', 5))
    _slow_min = int(getattr(_dj_settings, 'SYNC_SLOW_MINUTES', 60))

    _scheduler = BackgroundScheduler(timezone='Africa/Cairo')
    # File everything each job asks of SOFTECH under its job id (doc 30 telemetry).
    from apps.sync import softech_load as _sl
    _add_job = _scheduler.add_job

    from config.writers import WRITER_JOBS, writer_instance

    def _scoped_add_job(func, *args, **kwargs):
        name = kwargs.get('id') or getattr(func, '__name__', 'job')
        if name in WRITER_JOBS and not writer_instance():
            # P-54: only the writer instance schedules jobs that call a SOFTECH writer
            logger.info('[scheduler] %s not scheduled — WRITER_INSTANCE is False', name)
            return None
        return _add_job(_sl.scoped(func, f'job:{name}'), *args, **kwargs)
    _scheduler.add_job = _scoped_add_job
    # FAST lane — stock + sales + reactive hooks (cheap, high-frequency).
    _scheduler.add_job(
        _scheduled_fast_sync,
        'interval',
        minutes=_fast_min,
        id='softech_sync_fast',
        replace_existing=True,
        max_instances=1,       # never overlap; skip a tick if the previous run is still going
        misfire_grace_time=60,
    )
    # SLOW lane — items/customers/etc + master hooks (expensive, low-frequency).
    _scheduler.add_job(
        _scheduled_slow_sync,
        'interval',
        minutes=_slow_min,
        id='softech_sync_slow',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
        next_run_time=_slow_lane_first_run(_slow_min),
    )
    # NETWORK HEALTH — probe HQ + all operational branches (6 nodes) in parallel,
    # fail-fast, every fast interval. Isolated from the sync lanes so a down node
    # never delays data sync. Feeds the branch_watchdog map (HQ included).
    _scheduler.add_job(
        _probe_network_health,
        'interval',
        minutes=_fast_min,
        id='network_health_probe',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    # Nightly customer segmentation — runs at 02:00 Cairo time
    _scheduler.add_job(
        _run_segment_customers,
        'cron',
        hour=2, minute=0,
        id='segment_customers',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    _scheduler.add_job(
        _send_followup_reminders,
        'interval',
        minutes=15,
        id='followup_reminders',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    _scheduler.add_job(
        _auto_expire_reservations,
        'cron',
        hour=3, minute=0,
        id='auto_expire_reservations',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    _scheduler.add_job(
        _demand_recovery_escalation,
        'interval',
        hours=1,
        id='demand_recovery_escalation',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    # Demand-intake SLA escalation — every hour (TD-C003): unassigned 'new' (10m)
    # and stalled 'assigned' (20m) records → tiered breach alerts (HIGH alarm).
    _scheduler.add_job(
        _demand_sla_escalation,
        'interval',
        hours=1,
        id='demand_sla_escalation',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )
    # Snooze returns + personal reminders — every minute
    _scheduler.add_job(
        _process_reminders_and_snoozes,
        'interval',
        minutes=1,
        id='reminders_and_snoozes',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=55,
    )
    # Phone alerts — remind / escalate / expire, every minute
    _scheduler.add_job(
        _run_phone_alerts_tick,
        'interval',
        minutes=1,
        id='phone_alerts_tick',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=55,
    )
    # Branch morning brief (WhatsApp) — 09:00 Cairo daily
    _scheduler.add_job(
        _run_morning_brief,
        'cron',
        hour=9, minute=0,
        id='morning_brief',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=600,
    )
    # CRM delivery order sync — piccrmorders every 5 minutes (incremental, last 10 min)
    _scheduler.add_job(
        _sync_crm_delivery_orders,
        'interval',
        minutes=5,
        id='crm_delivery_sync',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    # Indirect-POS order reconcile — pushed orders → settled (read-only) every 5 min
    _scheduler.add_job(
        _reconcile_pos_orders,
        'interval',
        minutes=5,
        id='pos_orders_reconcile',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    # Indirect-POS flush — retry orders queued during a branch outage, every 2 min
    _scheduler.add_job(
        _flush_pos_orders,
        'interval',
        minutes=2,
        id='pos_orders_flush',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=60,
    )
    # F8 — SLA alerts — every 15 minutes
    _scheduler.add_job(
        _delivery_sla_alerts,
        'interval',
        minutes=15,
        id='delivery_sla_alerts',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=120,
    )
    # F14 — CSAT WhatsApp sender — every 30 minutes
    _scheduler.add_job(
        _delivery_csat_sender,
        'interval',
        minutes=30,
        id='delivery_csat_sender',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=120,
    )
    # Replication audit — daily at 04:00 Cairo: detect HQ→branch price/discount
    # changes (module OR direct SOFTECH edits) that a down branch missed, and
    # auto re-queue them for the native replication cycle.
    _scheduler.add_job(
        _run_replication_audit,
        'cron',
        hour=4, minute=0,
        id='pricing_replication_audit',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=600,
    )
    # Weekly full-catalog drift audit (#6) — Fridays 03:00 Cairo (low traffic)
    _scheduler.add_job(
        _run_replication_full_audit,
        'cron',
        day_of_week='fri', hour=3, minute=0,
        id='pricing_replication_full_audit',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=1800,
    )
    # Insurance cache sync — daily at 01:00 Cairo (after midnight, before segmentation)
    _scheduler.add_job(
        _sync_insurance_cache,
        'cron',
        hour=1, minute=0,
        id='insurance_cache_sync',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=600,   # 10-min grace — initial 90-day load can be slow
    )
    # Heartbeat — every minute, so /api/sync/scheduler-status/ can detect a
    # dead/stopped scheduler process.
    _scheduler.add_job(
        _write_heartbeat,
        'interval',
        minutes=1,
        id='scheduler_heartbeat',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=30,
    )

    # Transit Sync — every 15 minutes
    _scheduler.add_job(
        _sync_in_transit_transfers,
        'interval',
        minutes=15,
        id='sync_in_transit_transfers',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=120,
    )

    # B3 — Transfer SLA check — every hour
    _scheduler.add_job(
        _check_transfer_sla,
        'interval',
        hours=1,
        id='transfer_sla_check',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )

    # near_expiry_scan is retired (P-26): it scanned the empty StockBatch table. Expiry numbers come
    # from the StockExpiryBalance mirror (stock_expiry_sync, 05:30).

    # Approval escalation — every hour (SLA overdue steps)
    _scheduler.add_job(
        _escalate_overdue_approvals,
        'interval',
        hours=1,
        id='escalate_overdue_approvals',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )

    # Customer-case SLA escalation — every hour
    _scheduler.add_job(
        _escalate_breached_cases,
        'interval',
        hours=1,
        id='escalate_breached_cases',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )

    # Whisper nightly transcription — checks every 15 min, runs only inside its window
    _scheduler.add_job(
        _whisper_tick,
        'interval',
        minutes=15,
        id='whisper_tick',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )

    # Sales forecast engine — daily at 02:30 Cairo (after segmentation at 02:00)
    _scheduler.add_job(
        _run_forecast_job,
        'cron',
        hour=2, minute=30,
        id='sales_forecast',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=600,
    )

    # WhatsApp campaign queue drain — every 2 minutes
    _scheduler.add_job(
        _drain_wa_queue,
        'interval',
        minutes=2,
        id='wa_campaign_drain',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=30,
    )

    # (POS flush + reconcile are registered ONCE, above, as pos_orders_flush /
    # pos_orders_reconcile — a second copy here made two jobs push the same queue.
    # Security Batch 2 P-11 = doc 30 F7.)
    # Catch-up rebuild of the KPI rollups (every 30 min, only stale months) so the KPI
    # board, forecast scenarios and targets stay fresh — a closed month still picks up its
    # late sales, and the CC call-count pulls from the live Issabel CDR.
    _scheduler.add_job(
        _run_kpi_refresh, 'interval', minutes=30, id='kpi_refresh',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    # Monthly reminder (~11th) to refresh the external Egypt inflation figure that
    # grounds the forecast references (CAPMAS publishes around the 10th).
    _scheduler.add_job(
        _run_inflation_reminder, 'cron', day=11, hour=9, minute=0, id='inflation_reminder',
        replace_existing=True, max_instances=1, misfire_grace_time=86400,
    )
    # Refresh procurement.PurchaseLine before the insight reports so the purchasing
    # rules (price-creep, supplier concentration, etc.) run on current data.
    _scheduler.add_job(
        _run_procurement_refresh, 'interval', minutes=30, id='procurement_refresh',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    _scheduler.add_job(
        _run_seasonality_refresh, 'interval', hours=6, id='seasonality_refresh',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    # Incrementally mirror new purchase-expiry entries (main suppliers) right after
    # the procurement refresh — keeps the near-expiry physical audit report current.
    _scheduler.add_job(
        _run_purchase_expiry_sync, 'cron', hour=7, minute=0, id='purchase_expiry_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=1800,
    )
    # Small daily counts (Project 2) — hourly: lists appear after DailyCountSettings.job_hour, close
    # after the branch's closing time. Gated by DAILY_COUNT_ENABLED inside the job.
    _scheduler.add_job(
        _run_daily_count_job, 'cron', minute=5, id='daily_count_job',
        replace_existing=True, max_instances=1, misfire_grace_time=1800,
    )
    # Morning chain (P-56) — 07:30, after the procurement/purchase-expiry syncs:
    # A/P–A/R mirror (doc 23) → daily insights (doc 18) → supply follow-up sweep
    # (doc 24) → بدل الروشتة check (doc 25), each starting when the previous ends.
    _scheduler.add_job(
        _run_morning_chain, 'cron', hour=7, minute=30, id='morning_chain',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Nightly finance mirror (P-43) — 02:15, before the 03:xx catch-ups: last 3 months
    # of journal / expenses / treasury so /finance never shows a months-old ledger.
    _scheduler.add_job(
        _run_finance_nightly_sync, 'cron', hour=2, minute=15, id='finance_nightly_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Finance GL drafting - 08:30, after the 07:30 morning chain (A/P mirror) has finished.
    _scheduler.add_job(
        _run_gl_drafting, 'cron', hour=8, minute=30, id='gl_drafting',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # SOFTECH parallel-operation parity recheck - 07:30 (read-only; gated by SOFTECH_PARITY_RECHECK_ENABLED).
    _scheduler.add_job(
        _run_softech_parity_recheck, 'cron', hour=7, minute=30, id='softech_parity_recheck',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Finance GL ledger-vs-SOFTECH comparison - 03:30, after the 02:15 finance sync; plus one catch-up run
    # shortly after the scheduler starts when the last comparison is over a day old.
    _scheduler.add_job(
        _run_gl_compare_refresh, 'cron', hour=3, minute=30, id='gl_compare_refresh',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_gl_compare_catchup, 'date',
        run_date=timezone.now() + _dt.timedelta(minutes=5), id='gl_compare_catchup',
        replace_existing=True, max_instances=1,
    )
    # Owner BI (S1) - 06:15, after the 01:00-06:00 back-fill window and the 02:15 finance sync:
    # rebuild the last 3 months of ActualMonth (BI rows only; one AuditLog row per run).
    _scheduler.add_job(
        _run_bi_rebuild_recent, 'cron', hour=6, minute=15, id='bi_rebuild_recent',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Owner BI (S2) - 1st and 2nd of the month 06:30: capture the month-end cash / working-capital
    # figures (day 2 is the retry; no-op when already captured). One AuditLog row per capture.
    _scheduler.add_job(
        _run_bi_capture_month_end, 'cron', day='1,2', hour=6, minute=30, id='bi_capture_month_end',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Daily retention (P-56) — 04:45, quiet hour: engine-run detail rows, old
    # notifications, PBX raw events, allow-listed audit noise, slow-request log.
    _scheduler.add_job(
        _run_daily_retention, 'cron', hour=4, minute=45, id='daily_retention',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Retention watch: catch-up when the 04:45 slot was missed (PC off), plus the missed-run alert.
    _scheduler.add_job(
        _run_retention_watch, 'interval', minutes=15, id='retention_watch',
        replace_existing=True, max_instances=1, misfire_grace_time=300,
        next_run_time=timezone.now(),
    )
    # Weekly per-branch near-expiry worklist → branch managers (Sunday 08:00, D4).
    _scheduler.add_job(
        _run_expiry_worklists, 'cron', day_of_week='sun', hour=8, minute=0,
        id='expiry_worklists', replace_existing=True, max_instances=1,
        misfire_grace_time=3600,
    )
    # Return-window calendar (P-29): auto-close from doc 120 lines (hourly, local DB only) and the
    # monthly supplier digest + KPI snapshot on the 1st.
    _scheduler.add_job(
        _run_return_window_reconcile, 'interval', hours=1, id='return_window_reconcile',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_ap_review_digest, 'cron', day_of_week='sun', hour=9, minute=0, id='ap_review_digest',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )   # C15: weekly A/P review digest to finance (in-app, deduped per ISO week)
    _scheduler.add_job(
        _run_return_window_digest, 'cron', day=1, hour=8, minute=15, id='return_window_digest',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    # Near-expiry worklist (C04 / P-28): daily outcome check after the 05:30 stock-expiry sweep.
    _scheduler.add_job(
        _run_near_expiry_outcomes, 'cron', hour=6, minute=20, id='near_expiry_outcomes',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=6 * 3600,
    )
    # C21 delivery stuck-order close: hourly; SOFTECH read-only; switch off = dry-run list only.
    _scheduler.add_job(
        _run_delivery_stuck_autoclose, 'cron', minute=40, id='delivery_stuck_autoclose',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    # C31 fridge log: missed-reading check 15 min after each due time (local DB, in-app alerts only).
    _scheduler.add_job(
        _run_qa_fridge_missed, 'cron', hour='12,20', minute=15, id='qa_fridge_missed',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    # Supplier-portal robot leases (apps/rpa/portal/queue.py): every 5 min, local DB only.
    _scheduler.add_job(
        _run_portal_expire_leases, 'interval', minutes=5, id='rpa_portal_expire_leases',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=300,
    )
    # SOFTECH screen robot leases (apps/rpa/dispatch.py): every 5 min, local DB only. claim_next
    # sweeps too, but only while a device asks for work.
    _scheduler.add_job(
        _run_rpa_expire_leases, 'interval', minutes=5, id='rpa_expire_leases',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=300,
    )
    # Supplier-portal robot: daily 07:40, an Order History read for every stuck basket that may have
    # ordered and was not read since (or whose read failed). Local DB only; the robot does the read.
    _scheduler.add_job(
        _run_portal_history_check, 'cron', hour=7, minute=40, id='rpa_portal_history_check',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=6 * 3600,
    )
    # Dead-stock list (P-27): after each successful engine run (checked every 30 min, PG only).
    _scheduler.add_job(
        _run_dead_stock_snapshot, 'interval', minutes=30, id='dead_stock_snapshot',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    # ISR draft expiry (P-32): daily 06:30, PG only; does nothing until isr_draft_expiry_days > 0.
    _scheduler.add_job(
        _run_isr_draft_expiry, 'cron', hour=6, minute=30, id='isr_draft_expiry',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    # 13-week cash view (P-40): Saturday 06:00 snapshot, the week's first morning (weeks start Saturday).
    _scheduler.add_job(
        _run_cash_view_snapshot, 'cron', day_of_week='sat', hour=6, minute=0, id='cash_view_weekly_snapshot',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    # Received-without-order check (P-31): daily catch-up + digest after the morning purchases refresh.
    _scheduler.add_job(
        _run_receipt_check_daily, 'cron', hour=9, minute=10, id='receipt_check_daily',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    # Weekly reminder to revert stale near-expiry markdowns (Sunday 08:30).
    _scheduler.add_job(
        _run_markdown_revert_reminders, 'cron', day_of_week='sun', hour=8, minute=30,
        id='markdown_revert_reminders', replace_existing=True, max_instances=1,
        misfire_grace_time=3600,
    )
    # Daily multi-node stkbalexpiry mirror sweep (FEFO near-expiry / expired tabs).
    _scheduler.add_job(
        _run_stock_expiry_sync, 'cron', hour=5, minute=30, id='stock_expiry_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Calls (PBX CDR mirror): every 10 min + 03:55 nightly PIC re-link.
    _scheduler.add_job(
        _run_pbx_cdr_sync, 'interval', minutes=10, id='pbx_cdr_sync',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=600,
    )
    _scheduler.add_job(
        _run_pbx_cdr_relink, 'cron', hour=3, minute=55, id='pbx_cdr_relink',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_pic_facts, 'cron', hour=4, minute=15, id='pic_facts',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Stock Transactions Audit ledger (doc 32): every 2 h from 08:00 replaces the last 3 days;
    # 03:15 catch-up replaces 7 days + prunes beyond STOCK_AUDIT_WINDOW_DAYS.
    _scheduler.add_job(
        _run_stock_ledger_sync, 'cron', hour='8-23/2', minute=10, id='stock_ledger_sync',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=1800,
    )
    _scheduler.add_job(
        _run_stock_ledger_sync, 'cron', hour=3, minute=15, id='stock_ledger_catchup',
        kwargs={'days': 7}, replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # ETA history mirror (doc 36 §history): backfill rounds every 15 min, top-up of the last 3 days at 04:30.
    _scheduler.add_job(
        _run_eta_history_backfill, 'interval', minutes=15, id='eta_history_backfill',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=900,
    )
    _scheduler.add_job(
        _run_eta_history_topup, 'cron', hour=4, minute=30, id='eta_history_topup',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_eta_recon_daily, 'cron', hour=5, minute=15, id='eta_recon_daily',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # S5: the seal PC agent reads (and, switch on, replaces) the Invoicer's bulk EGS sheet at 03:00.
    _scheduler.add_job(
        _run_egs_sheet_agent_nightly, 'cron', hour=3, minute=0, id='egs_sheet_agent_nightly',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # AI GPC brick proposals for the ETA coding queue (switch TAX_GPC_AI_ENABLED, default off).
    _scheduler.add_job(
        _run_gpc_ai_suggest, 'cron', hour=2, minute=30, id='gpc_ai_suggest',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # HR attendance health (every 30 min): silent machine/agent, clock drift, falling log count.
    _scheduler.add_job(
        _run_attendance_health, 'interval', minutes=30, id='attendance_health',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=900,
    )
    # Sales history catch-up — 03:45 re-syncs the last 7 days (the fast lane only re-reads 2).
    _scheduler.add_job(
        _run_sales_history_catchup, 'cron', hour=3, minute=45, id='sales_history_catchup',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # RD-7: weekly wide re-sync (Sunday 02:50, 45 days): re-reads back-dated / edited documents and removes
    # invoices SOFTECH deleted; the stock ledger (replace-by-day) gets the same wide window. The sales half is
    # a logged no-op until SALES_WIDE_RESYNC_ENABLED is on (it deletes mirror invoices).
    _scheduler.add_job(
        _run_sales_history_wide_resync, 'cron', day_of_week='sun', hour=2, minute=50,
        id='sales_history_resync_weekly',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    _scheduler.add_job(
        _run_stock_ledger_sync, 'cron', day_of_week='sun', hour=2, minute=20, id='stock_ledger_resync_weekly',
        kwargs={'days': WIDE_RESYNC_DAYS}, replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    # Payment exception checks — 05:10 nightly; a no-op until payments.exception_checks_enabled is on.
    _scheduler.add_job(
        _run_payment_exception_checks, 'cron', hour=5, minute=10, id='payment_exception_checks',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Nightly itemssuppliers mirror (supplier ↔ item links + supplier item codes) — 04:30.
    _scheduler.add_job(
        _run_item_suppliers_sync, 'cron', hour=4, minute=30, id='item_suppliers_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # C09 follow-ups nightly — 01:30, before the 02:00 segmentation reads the missed refills.
    _scheduler.add_job(
        _run_followups_nightly, 'cron', hour=1, minute=30, id='followups_nightly',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600,
    )
    # WhatsApp refill reminders — 10:10 Cairo (customers awake, branches open).
    _scheduler.add_job(
        _run_refill_reminders, 'cron', hour=10, minute=10, id='refill_reminders',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Customer status HQ vs branch nodes (B7, read-only) — 06:40.
    _scheduler.add_job(
        _run_customer_status_drift, 'cron', hour=6, minute=40, id='customer_status_drift',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Delivery checker — yesterday's OTPs / portal links that did not reach the customer (read-only) — 07:10.
    _scheduler.add_job(
        _run_message_delivery_check, 'cron', hour=7, minute=10, id='message_delivery_check',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Duplicate customer-code merge queue (B7, read-only) — Saturday 05:30.
    _scheduler.add_job(
        _run_merge_candidates, 'cron', day_of_week='sat', hour=5, minute=30, id='customer_merge_candidates',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Gamification — score today every 30 min; close yesterday at 00:20.
    _scheduler.add_job(
        _run_gamification, 'interval', minutes=30, id='gamification_score',
        replace_existing=True, max_instances=1, misfire_grace_time=900,
    )
    _scheduler.add_job(
        _run_gamification, 'cron', hour=0, minute=20, id='gamification_day_close',
        kwargs={'close_day': True},
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _run_gamification_champions, 'cron', day=1, hour=1, minute=5,
        id='gamification_champions', replace_existing=True, max_instances=1,
        misfire_grace_time=6 * 3600,
    )
    # Gift-coupon lifecycle mirror + misuse digest — 06:20, after the overnight syncs.
    _scheduler.add_job(
        _run_coupon_lifecycle_sync, 'cron', hour=6, minute=20, id='coupon_lifecycle_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Nightly pos_cancel → PosCancelDaily rollup (lost-sale trends + demand/procurement feed).
    _scheduler.add_job(
        _run_pos_cancel_sync, 'cron', hour=5, minute=0, id='pos_cancel_sync',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    # Every 30 min: missed-sale reservation suggestions from our POS carts (no-op while flag OFF).
    _scheduler.add_job(
        _run_missed_sales, 'interval', minutes=30, id='missed_sales',
        replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=900,
    )
    # Every 3h: write OUR POS selection telemetry INTO SOFTECH pos_cancel (no-op while flag OFF).
    _scheduler.add_job(
        _run_pos_cancel_write, 'interval', hours=3, id='pos_cancel_write',
        replace_existing=True, max_instances=1, misfire_grace_time=1800,
    )
    # Coverage top-up after each engine run (new items / stale maxes) — gated,
    # idempotent, writes only what differs; checks every 30 min for a new run.
    _scheduler.add_job(
        _run_coverage_topup, 'interval', minutes=30, id='coverage_topup',
        replace_existing=True, max_instances=1, misfire_grace_time=900,
    )
    # Demand engine on a fixed schedule (owner: Sunday + Wednesday nights). Gated by
    # DEMAND_ENGINE_SCHEDULE_ENABLED inside the job; days/time from settings.
    _scheduler.add_job(
        _run_demand_engine_scheduled, 'cron',
        day_of_week=str(getattr(_dj_settings, 'DEMAND_ENGINE_SCHEDULE_DAYS', 'sun,wed')),
        hour=int(getattr(_dj_settings, 'DEMAND_ENGINE_SCHEDULE_HOUR', 1)),
        minute=int(getattr(_dj_settings, 'DEMAND_ENGINE_SCHEDULE_MINUTE', 0)),
        id='demand_engine_scheduled', replace_existing=True, max_instances=1,
        misfire_grace_time=3600,
    )
    # ── Narrative insight reports (doc 18) — bilingual, WhatsApp-delivered ─────
    # Timed after the overnight syncs so yesterday's data is complete (Africa/Cairo).
    _scheduler.add_job(   # C32: weekly HQ exception digest (Sunday, after the overnight engines)
        _run_hq_exception_digest, 'cron', day_of_week='sun', hour=9, minute=10, id='hq_exception_digest',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    _scheduler.add_job(   # C30: monthly phantom-substitution review list (1st, after the overnight engine)
        _run_phantom_review_monthly, 'cron', day=1, hour=9, minute=30, id='phantom_review_monthly',
        replace_existing=True, max_instances=1, misfire_grace_time=6 * 3600,
    )
    _scheduler.add_job(   # in-app help: weekly training digest to supervisors (Sunday, start of week)
        _help_training_digest, 'cron', day_of_week='sun', hour=8, minute=40, id='help_training_digest',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(   # in-app help: tell staff about training changes (cheap)
        _help_announce_training, 'cron', minute=20, id='help_announce_training',
        replace_existing=True, max_instances=1, misfire_grace_time=1800,
    )
    _scheduler.add_job(   # Sunday = start of the Egyptian work-week → prior-week report
        _insights_weekly, 'cron', day_of_week='sun', hour=8, minute=0, id='insights_weekly',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )
    _scheduler.add_job(   # 1st of the month → prior 30 days
        _insights_monthly, 'cron', day=1, hour=8, minute=30, id='insights_monthly',
        replace_existing=True, max_instances=1, misfire_grace_time=3600,
    )

    _scheduler.start()
    _write_heartbeat()   # initial beat so status is fresh immediately

    # Register an atexit hook so the scheduler stops BEFORE the thread-pool
    # atexit finalizer runs.  atexit callbacks fire in LIFO order, so
    # registering here (after module imports) means our hook executes first,
    # cleanly draining the scheduler before Python tears down the executor.
    import atexit
    atexit.register(stop_scheduler)

    logger.info("Sync scheduler started — runs every 30 minutes (Africa/Cairo)")
    logger.info("Segmentation job scheduled — runs daily at 02:00 Cairo")
    logger.info("Follow-up reminder job scheduled — runs every 15 minutes")
    logger.info("Auto-expire reservations job scheduled — runs daily at 03:00 Cairo")
    logger.info("CRM delivery sync scheduled — runs every 5 minutes (piccrmorders)")
    logger.info("Delivery SLA alerts — runs every 15 minutes")
    logger.info("Delivery CSAT sender — runs every 30 minutes")
    logger.info("Transfer SLA check scheduled — runs every hour")
    logger.info("Transit transfers sync scheduled — runs every 15 minutes")
    logger.info("Approval escalation — runs every hour")
    logger.info("Sales forecast engine — runs daily at 02:30 Cairo")
    logger.info("WhatsApp campaign queue drain — runs every 2 minutes")


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        try:
            # wait=False: don't block — just tell the scheduler to stop.
            # Any job currently running in its thread will finish naturally;
            # we won't wait for it during interpreter teardown to avoid
            # the "cannot schedule new futures after shutdown" chain.
            _scheduler.shutdown(wait=False)
            logger.info("Sync scheduler stopped")
        except Exception:
            pass  # ignore errors during interpreter teardown

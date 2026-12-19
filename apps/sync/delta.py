"""
apps/sync/delta.py — SOFTECH delta sync for stock and customers: SHADOW and ON (doc 40 §3, §4, §6.1).

Read-only against SOFTECH. In `shadow` the full read (sync_stock) still writes exactly as today; this module
then runs a small "rows stamped since the watermark" read and records which real changes it would have
missed, without writing a row it reads. In `on` the delta read writes, with one full read a day as the safety
net. `off` (the default) does nothing here.

Watermark rules (§3.1): a SOFTECH-side stamp taken from the rows' own column, never our clock; reads use it
minus a 10-minute overlap with `>=`; it only moves forward. A SOFTECH maximum below the stored watermark
(clock or sequence reset) re-seeds and is noted (S6). No watermark = seed only, never a delta from nothing.
"""
import datetime
import logging
import time

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger('elrezeiky.sync')

STOCK_STREAM = 'stkbal'
OVERLAP = datetime.timedelta(minutes=10)
SAMPLE_MAX = 20
FULL_HOUR = 4          # `on`: the first fast run at/after 04:00 Cairo each day is a full read (doc 40 §3.3)
_MODES = ('off', 'shadow', 'on')


def stock_mode():
    """off | shadow | on (doc 40 §3.2). `on` is switched only after 7 clean days of SHADOW and the owner's
    sign-off (S2); the switch itself lives in the server's .env."""
    mode = str(getattr(settings, 'SYNC_DELTA_STOCK', 'off') or 'off').strip().lower()
    return mode if mode in _MODES else 'off'


def _aware(naive):
    """A SOFTECH stamp (naive Cairo time) → aware datetime for storage."""
    if naive is None:
        return None
    if timezone.is_aware(naive):
        return naive
    return timezone.make_aware(naive, timezone.get_default_timezone())


def _naive(aware):
    return timezone.localtime(aware, timezone.get_default_timezone()).replace(tzinfo=None)


def _stamp(val):
    """A stamp from the cursor (datetime, or text from the driver) → naive datetime, or None."""
    if val is None:
        return None
    if isinstance(val, datetime.datetime):
        return val.replace(tzinfo=None) if timezone.is_aware(val) else val
    try:
        return datetime.datetime.fromisoformat(str(val).strip()[:19])
    except ValueError:
        return None


def delta_params(since):
    """Bound values for QUERY_STOCK_DELTA: the same point for both stamps it reads (modif_lastupdate, and
    trans_time_mq that the sales-rate writer sets)."""
    return [since, since]


def max_stamp(rows, index=6):
    stamps = [s for s in (_stamp(r[index]) for r in rows if len(r) > index) if s is not None]
    return max(stamps) if stamps else None


def shadow_stock(conn, *, changed_keys, new_keys, item_map, branch_map, full_max, rows_full, full_ms):
    """Compare one stock run's real changes with what a delta read returns. Never raises: a delta problem
    is recorded on the run and today's full sync carries on.

    changed_keys / new_keys: {(item_id, branch_id, store)} that changed / appeared this run (value change,
    sold-out zeroing, new row). item_map / branch_map: SOFTECH code → our id (as sync_stock built them).
    full_max: the largest modif_lastupdate in the full read (naive)."""
    from apps.sync.models import DeltaShadowRun, SyncWatermark
    from apps.sync.sybase_queries import QUERY_STOCK_DELTA

    now = timezone.now()
    wm, _ = SyncWatermark.objects.get_or_create(stream=STOCK_STREAM)
    wm.mode, wm.last_full_at, wm.last_full_ok = 'shadow', now, True
    stored = _naive(wm.value_ts) if wm.value_ts else None
    shadow = DeltaShadowRun(stream=STOCK_STREAM, rows_full=rows_full, rows_changed=len(changed_keys) + len(new_keys),
                            full_ms=int(full_ms), watermark_from=wm.value_ts)

    if stored is None or full_max is None:
        wm.value_ts = _aware(full_max)
        shadow.note, shadow.watermark_to = 'seed', wm.value_ts
        wm.save()
        shadow.save()
        return shadow
    # A small step back is normal: the full read only sees nowqty > 0, so when the newest-stamped row has just
    # sold out its maximum falls a little (43 s on 2026-11-22). Only a move further back than the overlap is a
    # SOFTECH clock or sequence reset (S6); within it the delta read still covers the gap.
    if full_max < stored - OVERLAP:
        logger.error('stkbal watermark moved backwards (stored %s, SOFTECH max %s) — re-seeded (doc 40 S6)',
                     stored, full_max)
        wm.value_ts = _aware(full_max)
        shadow.note = f'S6: SOFTECH max {full_max:%Y-%m-%d %H:%M:%S} < watermark {stored:%Y-%m-%d %H:%M:%S}; re-seeded'
        shadow.watermark_to = wm.value_ts
        wm.save()
        shadow.save()
        return shadow

    since = (stored - OVERLAP).strftime('%Y%m%d %H:%M:%S')
    t0 = time.monotonic()
    try:
        cur = conn.cursor()
        cur.execute(QUERY_STOCK_DELTA, delta_params(since))
        rows = cur.fetchall()
    except Exception as exc:                        # the shadow read must never break the real sync
        shadow.delta_ms = int((time.monotonic() - t0) * 1000)
        shadow.note = f'delta read error: {str(exc)[:150]}'
        logger.warning('stock delta shadow read failed: %s', exc)
        wm.save()
        shadow.save()
        return shadow
    shadow.delta_ms = int((time.monotonic() - t0) * 1000)

    delta_keys = set()
    for r in rows:
        item_id, branch_id = item_map.get(str(r[0])), branch_map.get(str(r[1]))
        if item_id and branch_id:
            delta_keys.add((item_id, branch_id, str(r[2])))
    missed = changed_keys - delta_keys
    missed_new = new_keys - delta_keys
    item_code = {v: k for k, v in item_map.items()}
    branch_code = {v: k for k, v in branch_map.items()}
    sample = sorted(f'{item_code.get(i, i)}/{branch_code.get(b, b)}/{s}' for i, b, s in missed)[:SAMPLE_MAX]

    shadow.rows_delta, shadow.missed, shadow.missed_new, shadow.missed_sample = (
        len(rows), len(missed), len(missed_new), sample)
    new_wm = max(s for s in (stored, max_stamp(rows), full_max) if s is not None)
    wm.value_ts = _aware(new_wm)
    shadow.watermark_to = wm.value_ts
    wm.last_delta_at, wm.rows_last_delta, wm.misses_last_shadow = now, len(rows), len(missed)
    wm.save()
    shadow.save()
    if missed:
        logger.warning('stock delta SHADOW missed %d changed rows (e.g. %s) — doc 40 S9', len(missed), sample[:3])
    return shadow


# ── ON mode (doc 40 §3.2–§3.4, §4.1) ─────────────────────────────────────────────────────────────────────────

def _full_boundary():
    """The most recent 04:00 Cairo: in `on` mode a stream needs one full read since then."""
    now = timezone.localtime(timezone.now(), timezone.get_default_timezone())
    boundary = now.replace(hour=FULL_HOUR, minute=0, second=0, microsecond=0)
    return boundary if now >= boundary else boundary - datetime.timedelta(days=1)


def stock_full_due():
    """Why this `on` run must be a full read, or None for a delta run: 'first' (no usable watermark or the last
    full failed) or 'nightly' (no full read since the most recent 04:00 Cairo — a PC that slept through 04:00
    catches up on its first run after waking)."""
    from apps.sync.models import SyncWatermark
    wm = SyncWatermark.objects.filter(stream=STOCK_STREAM).first()
    if wm is None or wm.value_ts is None or not wm.last_full_ok or wm.last_full_at is None:
        return 'first'
    return 'nightly' if wm.last_full_at < _full_boundary() else None


def delta_write_stock(conn, sync_run):
    """One `on` delta run: read the rows stamped since the watermark (minus the overlap, sold-out rows included as
    0) and write the ones that changed, with the watermark, in one transaction. Never runs the sold-out zeroing
    step. Returns rows read, or None when the caller must fall back to a full read (no watermark, read error)."""
    from django.db import transaction
    from apps.branches.models import Branch
    from apps.catalog.models import Item, ItemStock
    from apps.sync.models import SyncLog, SyncWatermark
    from apps.sync.sybase_queries import QUERY_STOCK_DELTA
    from apps.sync.tasks import _to_stock_qty

    wm = SyncWatermark.objects.filter(stream=STOCK_STREAM).first()
    if wm is None or wm.value_ts is None:
        return None
    stored = _naive(wm.value_ts)
    try:
        cur = conn.cursor()
        cur.execute(QUERY_STOCK_DELTA, delta_params((stored - OVERLAP).strftime('%Y%m%d %H:%M:%S')))
        rows = cur.fetchall()
    except Exception as exc:
        logger.warning('stock delta read failed, falling back to a full read: %s', exc)
        return None

    item_map = {i.softech_id: i.id for i in Item.objects.only('id', 'softech_id')}
    branch_map = {b.softech_branch_id: b.id for b in Branch.objects.only('id', 'softech_branch_id')}
    snapshot = {}
    for r in rows:
        item_id, branch_id = item_map.get(str(r[0])), branch_map.get(str(r[1]))
        if item_id and branch_id:
            o = ItemStock(item_id=item_id, branch_id=branch_id, softech_store_code=str(r[2]),
                          quantity_on_hand=_to_stock_qty(r[3]), monthly_qty=_to_stock_qty(r[4]),
                          on_order_qty=_to_stock_qty(r[5]))
            snapshot[(item_id, branch_id, o.softech_store_code)] = o
    current = {}
    if snapshot:
        items = {k[0] for k in snapshot}
        branches = {k[1] for k in snapshot}
        for i, b, s, q, m, o in ItemStock.objects.filter(item_id__in=items, branch_id__in=branches).values_list(
                'item_id', 'branch_id', 'softech_store_code', 'quantity_on_hand', 'monthly_qty', 'on_order_qty'):
            current[(i, b, s)] = (q, m, o)
    changed = [o for key, o in snapshot.items()
               if (key in current and current[key] != (o.quantity_on_hand, o.monthly_qty, o.on_order_qty))
               or (key not in current and o.quantity_on_hand > 0)]
    new_max = max_stamp(rows)
    with transaction.atomic():               # the watermark moves with the rows it covers (§3.1)
        if changed:
            ItemStock.objects.bulk_create(
                changed, update_conflicts=True, unique_fields=['item', 'branch', 'softech_store_code'],
                update_fields=['quantity_on_hand', 'monthly_qty', 'on_order_qty', 'last_synced'], batch_size=1000)
        if new_max is not None and new_max > stored:
            wm.value_ts = _aware(new_max)
        wm.mode, wm.last_delta_at, wm.rows_last_delta = 'on', timezone.now(), len(rows)
        wm.save()
    SyncLog.objects.create(sync_run=sync_run, table_name='stkbal', records_processed=len(changed))
    logger.info('Stock delta: %d rows read, %d changed', len(rows), len(changed))
    return len(rows)


def record_full_on(*, reason, changed_keys, zeroed_keys, branch_map, full_max, rows_full, full_ms):
    """After a full read in `on` mode: reset the watermark from the rows' own stamps (re-seed on a real SOFTECH
    clock reset beyond the overlap, S6) and store how many rows the full read had to correct (§6.2 for ON)."""
    from apps.sync.models import StockFullCheck, SyncWatermark

    wm, _ = SyncWatermark.objects.get_or_create(stream=STOCK_STREAM)
    stored = _naive(wm.value_ts) if wm.value_ts else None
    note = ''
    if stored is not None and full_max is not None and full_max < stored - OVERLAP:
        logger.error('stkbal watermark moved backwards (stored %s, SOFTECH max %s) — re-seeded (doc 40 S6)',
                     stored, full_max)
        note = f'S6: SOFTECH max {full_max:%Y-%m-%d %H:%M:%S} < watermark {stored:%Y-%m-%d %H:%M:%S}; re-seeded'
        wm.value_ts = _aware(full_max)
    elif full_max is not None:
        wm.value_ts = _aware(max(s for s in (stored, full_max) if s is not None))
    now = timezone.now()
    wm.mode, wm.last_full_at, wm.last_full_ok = 'on', now, True
    wm.save()

    code = {v: k for k, v in branch_map.items()}
    per_branch = {}
    for key in changed_keys:
        per_branch.setdefault(str(code.get(key[1], key[1])), {'corrected': 0, 'zeroed': 0})['corrected'] += 1
    for key in zeroed_keys:
        per_branch.setdefault(str(code.get(key[1], key[1])), {'corrected': 0, 'zeroed': 0})['zeroed'] += 1
    return StockFullCheck.objects.create(
        at=now, reason=reason, rows_full=rows_full, corrected=len(changed_keys), zeroed=len(zeroed_keys),
        per_branch=per_branch, ok=not changed_keys and not zeroed_keys, full_ms=int(full_ms), note=note)


# ── Customers (doc 40 §4.2, §6.1): SHADOW comparison, also run after each full read in ON ─────────────────────
#
# The hourly full customer read still writes, exactly as today. In `shadow` three small reads run after it and
# are only compared: localcustomers rows by table_dumped (indexed) and by trans_time (not indexed), and the PICs
# whose personphones rows changed. The run records which real changes none of them returned (missed), and which
# changes ONLY ONE of them caught — that answers gate G2 (which stamp moves when a field changes). Each read's HQ
# disk cost (server @@total_read before/after) goes in the note, because the disk is what slows the call centre.

CUSTOMER_STREAM = 'localcustomers'
CUSTOMER_STAMPS = (('dumped', 'localcustomers.table_dumped'), ('trans', 'localcustomers.trans_time'),
                   ('phones', 'personphones'))
# Fields filled from personsdata (the LEFT JOIN), not from localcustomers: a change there stamps nothing in
# localcustomers. personsdata is 1.8 k rows, so an ON mode reads it in full every run; SHADOW counts such
# changes apart and does not call them misses.
PERSONSDATA_FIELDS = ('softech_ptcode', 'softech_ptclassifcode', 'softech_global_code')


def customers_mode():
    """off | shadow | on (doc 40 §4.2). `on` is switched only with the owner's sign-off (S2), in the server's
    .env."""
    mode = str(getattr(settings, 'SYNC_DELTA_CUSTOMERS', 'off') or 'off').strip().lower()
    return mode if mode in _MODES else 'off'


def customer_key(pic, softech_id):
    """The mirror's unique key: the PIC when there is one, else the per-branch customer number."""
    pic = str(pic or '').strip()
    return pic if pic else f'id:{softech_id}'


def _row_key(r):
    try:
        cust = str(int(float(r[1]))) if r[1] is not None else ''
    except (TypeError, ValueError):
        cust = str(r[1]).strip()
    return customer_key(r[10], cust)


def _total_reads(conn):
    from apps.sync.sybase_queries import QUERY_TOTAL_READS
    try:
        cur = conn.cursor()
        cur.execute(QUERY_TOTAL_READS)
        return int(cur.fetchall()[0][0])
    except Exception:
        return None


def _delta_read(conn, sql, since):
    """(rows, ms, physical reads on the server or None, error text or '')."""
    before = _total_reads(conn)
    t0 = time.monotonic()
    try:
        cur = conn.cursor()
        cur.execute(sql, [since])
        rows = cur.fetchall()
    except Exception as exc:                        # a shadow read must never break the real sync
        return [], int((time.monotonic() - t0) * 1000), None, str(exc)[:60]
    ms = int((time.monotonic() - t0) * 1000)
    after = _total_reads(conn)
    reads = after - before if before is not None and after is not None else None
    return rows, ms, reads, ''


def _stamp_limit():
    """Stamps later than this are ignored for a watermark: a row with a future date (a wrong PC clock) would
    otherwise push the watermark ahead and hide every real edit until that date. Too low is always safe."""
    return _naive(timezone.now()) + OVERLAP


def sane_max(rows, index):
    limit = _stamp_limit()
    stamps = [s for s in (_stamp(r[index]) for r in rows if len(r) > index) if s is not None and s <= limit]
    return max(stamps) if stamps else None


def phones_max(conn):
    """Newest personphones stamp, blocked rows included. Errors go to the caller (a full read in `on`)."""
    from apps.sync.sybase_queries import QUERY_PHONES_MAX_STAMP
    cur = conn.cursor()
    cur.execute(QUERY_PHONES_MAX_STAMP, [_stamp_limit().strftime('%Y%m%d %H:%M:%S')])
    rows = cur.fetchall()
    return _stamp(rows[0][0]) if rows else None


def shadow_customers(conn, *, changed_keys, new_keys, personsdata_only, full_max, rows_full, full_ms,
                     mode='shadow', reason=''):
    """Compare one full customer run's real changes with what the delta reads return. Never raises.

    In `on` the same comparison follows each full read (reason: first / nightly / full_lane / fallback): missed =
    customers the delta runs had left different from SOFTECH, which this full read has just corrected.

    changed_keys / new_keys: customer keys (customer_key) whose localcustomers or phone fields changed this run /
    that are new. personsdata_only: how many changed only in personsdata fields (not a miss, see above).
    full_max: {'dumped'|'trans'|'phones': largest stamp in the full read (naive) or None}."""
    from apps.sync.models import DeltaShadowRun, SyncWatermark
    from apps.sync.sybase_queries import (QUERY_CUSTOMERS_DELTA_DUMPED, QUERY_CUSTOMERS_DELTA_TRANS,
                                          QUERY_PHONE_PICS_DELTA)
    try:
        now = timezone.now()
        marks = {}
        for short, stream in CUSTOMER_STAMPS:
            wm, _ = SyncWatermark.objects.get_or_create(stream=stream)
            wm.mode, wm.last_full_at, wm.last_full_ok = mode, now, True
            marks[short] = wm
        shadow = DeltaShadowRun(stream=CUSTOMER_STREAM, rows_full=rows_full,
                                rows_changed=len(changed_keys) + len(new_keys), full_ms=int(full_ms),
                                watermark_from=marks['trans'].value_ts)

        stored = {k: (_naive(wm.value_ts) if wm.value_ts else None) for k, wm in marks.items()}
        # First run (or a stamp that has just appeared): seed only. A stamp SOFTECH never fills stays unset
        # and its read is skipped below, instead of seeding for ever.
        seeded = [k for k in marks if stored[k] is None and full_max.get(k) is not None]
        if seeded or all(v is None for v in stored.values()):
            for k in seeded:
                marks[k].value_ts = _aware(full_max[k])
            for wm in marks.values():
                wm.save()
            shadow.note, shadow.watermark_to = 'seed', marks['trans'].value_ts
            shadow.save()
            return shadow
        reset = [k for k in stored if full_max.get(k) is not None and full_max[k] < stored[k] - OVERLAP]
        if reset:
            logger.error('customer watermark(s) %s moved backwards — re-seeded (doc 40 S6)', reset)
            for k in reset:
                marks[k].value_ts = _aware(full_max[k])
            for wm in marks.values():
                wm.save()
            shadow.note = f'S6: {",".join(reset)} moved backwards; re-seeded'[:200]
            shadow.save()
            return shadow

        def read(k, sql):
            if stored[k] is None:                  # SOFTECH has no value in this stamp column: nothing to read
                return [], 0, 0, 'n/a'
            return _delta_read(conn, sql, (stored[k] - OVERLAP).strftime('%Y%m%d %H:%M:%S'))

        d_rows, d_ms, d_io, d_err = read('dumped', QUERY_CUSTOMERS_DELTA_DUMPED)
        t_rows, t_ms, t_io, t_err = read('trans', QUERY_CUSTOMERS_DELTA_TRANS)
        p_rows, p_ms, p_io, p_err = read('phones', QUERY_PHONE_PICS_DELTA)
        by_dumped = {_row_key(r) for r in d_rows}
        by_trans = {_row_key(r) for r in t_rows}
        by_phones = {str(r[0] or '').strip() for r in p_rows} - {''}
        seen = by_dumped | by_trans | by_phones
        real = set(changed_keys) | set(new_keys)
        missed = set(changed_keys) - seen
        missed_new = set(new_keys) - seen

        shadow.rows_delta = len(d_rows) + len(t_rows) + len(p_rows)
        shadow.delta_ms = d_ms + t_ms + p_ms
        shadow.missed, shadow.missed_new = len(missed), len(missed_new)
        shadow.missed_sample = sorted(missed | missed_new)[:SAMPLE_MAX]
        only = {'dumped': len(real & (by_dumped - by_trans - by_phones)),
                'trans': len(real & (by_trans - by_dumped - by_phones)),
                'phones': len(real & (by_phones - by_dumped - by_trans))}

        def part(name, rows, ms, io, err):
            return f'{name} {len(rows)}r/{ms}ms/{"?" if io is None else io}io' + (f' ERR {err}' if err else '')
        shadow.note = ((f'full read: {reason}; ' if mode == 'on' else '')
                       + '; '.join([part('dumped', d_rows, d_ms, d_io, d_err), part('trans', t_rows, t_ms, t_io, t_err),
                                    part('phones', p_rows, p_ms, p_io, p_err)])
                       + f'; only d/t/p {only["dumped"]}/{only["trans"]}/{only["phones"]}; pd {personsdata_only}')[:200]

        # Only what the FULL read saw may move a watermark: the small reads run minutes later, so a customer they
        # return may not be in our copy yet (seen live 2026-12-18: added 19:34, between the two reads).
        for k, wm in marks.items():
            vals = [s for s in (stored[k], full_max.get(k)) if s is not None]
            if vals:
                wm.value_ts = _aware(max(vals))
                wm.last_delta_at = now
        marks['dumped'].rows_last_delta = len(d_rows)
        marks['trans'].rows_last_delta = len(t_rows)
        marks['phones'].rows_last_delta = len(p_rows)
        for wm in marks.values():
            wm.misses_last_shadow = len(missed) + len(missed_new)
            wm.save()
        shadow.watermark_to = marks['trans'].value_ts
        shadow.save()
        if missed or missed_new:
            logger.warning('customer delta %s missed %d changed + %d new customers (e.g. %s) — doc 40 S9',
                           mode.upper(), len(missed), len(missed_new), shadow.missed_sample[:3])
        return shadow
    except Exception as exc:
        logger.warning('customer delta shadow failed: %s', exc)
        return None


def customer_changes(with_pic, without_pic, fields):
    """Before the full read writes: which customers really changed against our copy, keyed by customer_key.
    Returns (changed_keys, new_keys, personsdata_only_count). `fields` = the fields the full read writes,
    minus labels (they follow the lookup tables, not the customer row)."""
    from apps.customers.models import Customer

    cmp_fields = [f for f in fields if f not in ('person_type_label', 'person_classif_label', 'is_guest')]
    current = {}
    for vals in Customer.objects.filter(is_guest=False).values_list('softech_pic', 'softech_id', *cmp_fields):
        pic, sid = vals[0], vals[1]
        current[customer_key(pic, sid)] = dict(zip(cmp_fields, vals[2:]))
    changed, new, pd_only = set(), set(), 0
    for obj in list(with_pic) + list(without_pic):
        key = customer_key(obj.softech_pic, obj.softech_id)
        old = current.get(key)
        if old is None:
            new.add(key)
            continue
        diff = {f for f in cmp_fields if getattr(obj, f) != old[f]}
        if not diff:
            continue
        if diff <= set(PERSONSDATA_FIELDS):
            pd_only += 1
        else:
            changed.add(key)
    return changed, new, pd_only


# ── Customers ON (doc 40 §3.2–§3.4, §4.2) ────────────────────────────────────────────────────────────────────

CUSTOMER_DELTA_MAX = 3000    # more touched customers than this (a mass update): a full read is simpler and safer
PIC_CHUNK = 200


def customers_full_due():
    """Why this `on` run must be a full read, or None for a delta run: 'first' (a watermark is missing, or the
    last full read was not made in `on`) or 'nightly' (no full read since the most recent 04:00 Cairo)."""
    from apps.sync.models import SyncWatermark
    marks = {w.stream: w for w in SyncWatermark.objects.filter(stream__in=[s for _, s in CUSTOMER_STAMPS])}
    if len(marks) < len(CUSTOMER_STAMPS) or any(
            w.mode != 'on' or not w.last_full_ok or w.last_full_at is None for w in marks.values()):
        return 'first'
    if any(marks[s].value_ts is None for _, s in CUSTOMER_STAMPS):
        return 'first'                              # every one of the three reads is needed (gate G2)
    boundary = _full_boundary()
    return 'nightly' if any(w.last_full_at < boundary for w in marks.values()) else None


def _personsdata_changes(rows):
    """PICs of our customers whose personsdata fields (channel, person type, global code) differ from SOFTECH,
    including customers no longer in personsdata. Nothing is stamped for these, hence the full small read."""
    from apps.customers.models import Customer

    softech = {}
    for r in rows:
        code = str(r[0] or '').strip()
        if code:
            softech.setdefault(code, set()).add(tuple(str(v or '').strip() for v in r[1:4]))
    real = Customer.objects.filter(is_guest=False, is_account_placeholder=False).exclude(softech_pic=None)
    fields = ('softech_pic',) + PERSONSDATA_FIELDS
    out = {v[0] for v in real.filter(softech_pic__in=list(softech)).values_list(*fields)
           if tuple(v[1:]) not in softech[v[0]]}
    for pic in real.exclude(softech_ptcode='', softech_ptclassifcode='', softech_global_code='') \
            .values_list('softech_pic', flat=True):
        if pic not in softech:
            out.add(pic)
    return out


def delta_write_customers(conn, sync_run):
    """One `on` customers run: find the customers stamped since the watermarks (either localcustomers stamp, a
    phone row, or different personsdata fields), read those customers and all their phones again by PIC, and write
    the ones that differ, with the watermarks, in one transaction. Returns customers read, or None when the caller
    must fall back to a full read (read error, a row without a PIC, or a mass update)."""
    from django.db import transaction
    from apps.branches.models import Branch
    from apps.customers.models import Customer
    from apps.sync import sybase_queries as q
    from apps.sync import tasks
    from apps.sync.models import SyncLog, SyncWatermark

    marks = {short: SyncWatermark.objects.get(stream=stream) for short, stream in CUSTOMER_STAMPS}

    def fetch(sql, params=()):
        cur = conn.cursor()
        cur.execute(sql, list(params)) if params else cur.execute(sql)
        return cur.fetchall()

    def since(short):
        return [(_naive(marks[short].value_ts) - OVERLAP).strftime('%Y%m%d %H:%M:%S')]

    try:
        labels = tasks._customer_labels(conn)
        if not labels[3]:
            return None
        dumped = fetch(q.QUERY_CUSTOMERS_DELTA_DUMPED, since('dumped'))
        trans = fetch(q.QUERY_CUSTOMERS_DELTA_TRANS, since('trans'))
        phone_pics = fetch(q.QUERY_PHONE_PICS_DELTA, since('phones'))
        touched = {str(r[10] or '').strip() for r in list(dumped) + list(trans)}
        if '' in touched:
            logger.warning('customer delta: a customer without a PIC — full read instead')
            return None
        touched |= {str(r[0] or '').strip() for r in phone_pics} - {''}
        touched |= _personsdata_changes(fetch(q.QUERY_PERSONSDATA_FIELDS))
        if len(touched) > CUSTOMER_DELTA_MAX:
            logger.warning('customer delta: %d customers touched at once — full read instead', len(touched))
            return None
        rows, phone_map = [], {}
        pics = sorted(touched)
        for i in range(0, len(pics), PIC_CHUNK):
            chunk = pics[i:i + PIC_CHUNK]
            rows += fetch(q.customers_by_pic_sql(len(chunk)), chunk)
            for r in fetch(q.phones_by_pic_sql(len(chunk)), chunk):
                pic, number = str(r[0] or '').strip(), str(r[1] or '').strip()
                if pic and number:
                    phone_map.setdefault(pic, []).append(number)
    except Exception as exc:
        logger.warning('customer delta read failed, falling back to a full read: %s', exc)
        return None

    branch_map = {b.softech_branch_id: b.id for b in Branch.objects.only('id', 'softech_branch_id')}
    customers, no_pic, _ = tasks._build_customers(rows, phone_map, labels, branch_map)
    if no_pic:
        return None
    fields = tasks._customer_update_fields()
    current = {v[0]: v[1:] for v in Customer.objects.filter(softech_pic__in=[c.softech_pic for c in customers])
               .values_list('softech_pic', *fields)}
    changed = [c for c in customers if current.get(c.softech_pic) != tuple(getattr(c, f) for f in fields)]

    new_max = {'dumped': sane_max(dumped, 21), 'trans': sane_max(trans, 20), 'phones': sane_max(phone_pics, 1)}
    read = {'dumped': len(dumped), 'trans': len(trans), 'phones': len(phone_pics)}
    now = timezone.now()
    with transaction.atomic():               # the watermarks move with the rows they cover (§3.1)
        tasks._write_customers(changed, [], fields)
        for short, wm in marks.items():
            if new_max[short] is not None and new_max[short] > _naive(wm.value_ts):
                wm.value_ts = _aware(new_max[short])
            wm.mode, wm.last_delta_at, wm.rows_last_delta = 'on', now, read[short]
            wm.save()
    tasks._merge_guests(None)
    SyncLog.objects.create(sync_run=sync_run, table_name='localcustomers', records_processed=len(changed))
    logger.info('Customers delta: %d read, %d changed', len(customers), len(changed))
    return len(customers)

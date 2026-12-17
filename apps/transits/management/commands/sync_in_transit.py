"""
apps/transits/management/commands/sync_in_transit.py

SOFTECH → local cache sync for inter-branch transfers (doccode='125').

KEY SOFTECH FACTS (empirically verified 2026-07-20, e.g. doc 103486):
  • Document numbers are a sequence PER (branch, doc-type) — NOT globally
    unique. The same docnumber exists simultaneously for unrelated documents
    (e.g. doccode 115) at other branches. Every query MUST filter doccode
    (and branch where applicable); identity = (docnumber, supplying branch).
  • The 125 header carries its true destination: stktransm.cust_branch_code.
  • The receipt is a doccode='25' document at the RECEIVING branch with its
    OWN docnumber (receiver's sequence); it links back to the 125 via
    stktransm.docnumber2 = the 125's docnumber (cust_branch_code = sender).

What this command does:
  1. Queries stktransm for doccode='125' headers in the lookback window
     (default 30 days), including cust_branch_code = the destination.
  2. For each document:
     a. Fetches the issued line items (stktrans, doccode='125', source branch).
     b. Detects receipt via the 25-header (docnumber2 link, see above).
     c. When received, fetches the 25-document's own lines and reconciles
        them against the issued side → missing items / qty diffs / value diff.
  3. Upserts into InTransitTransfer keyed by (docnumber, supplying branch) —
     creates new records, updates changed ones, and CLEARS stale receipt data
     recorded by the old same-docnumber heuristic (false receipts).
  4. Refreshes computed fields (priority, days_in_transit, cancellation_available).
  5. Fires notifications for new alerts (day 4 warning, day 7 high, day 14 critical)
     plus a one-off alert whenever a 125↔25 discrepancy is first detected.
  6. Attempts to link to existing TransferRequest by erp_reference match.

ABSOLUTE RULE: SELECT ONLY on Sybase. Never INSERT/UPDATE/DELETE on SOFTECH.
"""
import datetime
import logging

from django.db.models import Q
from django.core.management.base import BaseCommand
from django.utils import timezone

logger = logging.getLogger('elrezeiky.transits')

# After this many receipt checks in a row fail even after a reconnect, SOFTECH is
# treated as down for the rest of the run: no further reconnect attempts (each one
# can cost ~22s on a dead network), every remaining check counts as failed.
RECEIPT_FAILURE_BREAKER = 3


class ReceiptCheckError(Exception):
    """The receipt (doc 25) query could not run. Means "unknown" — NEVER "not received"."""


class _ReconnectingConnection:
    """Wraps the jConnect connection so a dropped session can be reopened mid-run
    (2026-10-30: one drop used to fail every remaining check → 13,320 false
    'in transit' results in 10 days)."""

    def __init__(self, factory):
        self._factory = factory
        self._conn = factory()

    def cursor(self):
        return self._conn.cursor()

    def reconnect(self):
        try:
            self._conn.close()
        except Exception:
            pass
        self._conn = self._factory()

    def close(self):
        self._conn.close()


# ── SOFTECH query constants ───────────────────────────────────────────────────
# doccode '125' = صرف تبادل بين الفروع (inter-branch issue from supplying branch)
# doccode '25'  = استلام تبادل بين الفروع (receipt at the destination branch)

_QUERY_TRANSIT_HEADERS = """
    SELECT sm.docnumber, sm.doccode, sm.branchcode, sm.docdate,
           sm.docvalue, sm.usercode, sm.storecode, sm.cust_branch_code
    FROM SOFTECHDB9.dbo.stktransm sm
    WHERE sm.doccode = '125'
      AND sm.docdate >= ?
    ORDER BY sm.docdate DESC
"""

# Receipt header at the destination: its docnumber2 points back at the 125's
# docnumber, cust_branch_code = the sending branch. docdate bound helps the
# optimizer and is always true (receipt can't precede issue).
_QUERY_RECEIPT = """
    SELECT sm.docnumber, sm.docdate
    FROM SOFTECHDB9.dbo.stktransm sm
    WHERE sm.doccode = '25'
      AND sm.branchcode = ?
      AND sm.cust_branch_code = ?
      AND sm.docnumber2 = ?
      AND sm.docdate >= ?
"""

# Line items of ONE document side: (docnumber, branch, doccode) — the doccode
# filter is essential because docnumbers collide across document types.
# itemexpirydate = batch expiry, item_partno = batch/lot number (رقم التشغيلة) —
# both feed the picking-sheet export. If the rich query fails on this SOFTECH
# build (column missing), we fall back to the legacy column set.
_QUERY_ITEMS = """
    SELECT st.itemcode, st.transqty, st.transprice_total, st.storecode, st.trans_time,
           st.itemexpirydate, st.item_partno
    FROM SOFTECHDB9.dbo.stktrans st
    WHERE st.docnumber = ?
      AND st.branchcode = ?
      AND st.doccode = ?
    ORDER BY st.itemcode
"""

_QUERY_ITEMS_LEGACY = """
    SELECT st.itemcode, st.transqty, st.transprice_total, st.storecode, st.trans_time
    FROM SOFTECHDB9.dbo.stktrans st
    WHERE st.docnumber = ?
      AND st.branchcode = ?
      AND st.doccode = ?
    ORDER BY st.itemcode
"""

NEAR_EXPIRY_DAYS = 45   # keep in sync with InTransitTransfer.has_near_expiry


# Documents in a final state (fully received without a mismatch, or force-closed)
# are not re-read from SOFTECH on every run (doc 30 F3) — only once per
# FINAL_RECHECK_HOURS (the first run after a scheduler restart is always full), so
# a late correction in SOFTECH is still picked up the same day. Mismatches and
# anything still open are re-read on every run, as before.
FINAL_RECHECK_HOURS = 24
_last_full_pass = None   # monotonic seconds; per process (the scheduler)


def _full_pass_due(now=None) -> bool:
    import time
    now = time.monotonic() if now is None else now
    return _last_full_pass is None or now - _last_full_pass >= FINAL_RECHECK_HOURS * 3600


class Command(BaseCommand):
    help = (
        'Sync SOFTECH inter-branch transfers (doccode=125) into InTransitTransfer cache. '
        'READ-ONLY on Sybase. Safe to run at any frequency.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--days', type=int, default=30,
            help='How many days back to scan SOFTECH (default: 30)',
        )
        parser.add_argument(
            '--doc', type=str, default='',
            help='Sync a specific document number only (for debugging)',
        )
        parser.add_argument(
            '--date', type=str, default='',
            help='With --doc: approximate issue date (YYYY-MM-DD) — bounds the '
                 'header scan so it can use the docdate index (stktransm has '
                 'no index on docnumber alone)',
        )
        parser.add_argument(
            '--full', action='store_true',
            help='Re-read every document in the window from SOFTECH, including '
                 'final (received / force-closed) ones — otherwise done once a day',
        )

    def handle(self, *args, **options):
        days   = options['days']
        single = options['doc'].strip()
        single_date = options.get('date', '').strip()
        start  = timezone.now()

        self.stdout.write(
            f'[sync_in_transit] Starting — lookback {days}d'
            + (f', single doc={single}' if single else '')
        )
        logger.info('[sync_in_transit] Starting sync (lookback=%dd)', days)

        try:
            conn = _ReconnectingConnection(self._get_connection)
        except Exception as exc:
            logger.error('[sync_in_transit] Cannot connect to SOFTECH: %s', exc)
            self.stderr.write(f'SOFTECH connection failed: {exc}')
            return

        global _last_full_pass
        import time
        full = bool(options.get('full')) or bool(single) or _full_pass_due()
        try:
            stats = self._sync(conn, days, single, single_date, full=full)
            if full and not single:
                _last_full_pass = time.monotonic()
        finally:
            try:
                conn.close()
            except Exception:
                pass

        elapsed = (timezone.now() - start).total_seconds()
        msg = (
            f'[sync_in_transit] Done in {elapsed:.1f}s — '
            f'created={stats["created"]}, updated={stats["updated"]}, '
            f'skipped={stats["skipped"]}, errors={stats["errors"]}, '
            f'receipt_check_failed={stats.get("receipt_check_failed", 0)}, '
            f'final_not_reread={stats.get("final_cached", 0)}'
            + (' (full pass)' if full else '')
        )
        self.stdout.write(msg)
        logger.info(msg)

    # ── Internals ─────────────────────────────────────────────────────────────

    def _get_connection(self):
        from config.sybase import get_sybase_connection
        return get_sybase_connection()

    def _sync(self, conn, days: int, single_doc: str, single_date: str = '',
              full: bool = True) -> dict:
        """Main sync loop. Returns stats dict. `full=False` answers final documents
        from the cache instead of SOFTECH (see FINAL_RECHECK_HOURS)."""
        from django.db import transaction
        from apps.branches.models import Branch
        from apps.transits.models import (
            InTransitAuditEvent, InTransitNote, InTransitTransfer,
            compute_reconciliation,
        )
        from apps.transfers.models import TransferRequest

        stats = {'created': 0, 'updated': 0, 'skipped': 0, 'errors': 0, 'final_cached': 0,
                 'receipt_check_failed': 0}
        # Alerts only go out for transfers whose receipt status was verified this run.
        run_started = timezone.now()
        self._receipt_failures_in_a_row = 0

        # ── Build branch lookup: softech_branch_id → Branch ──────────────────
        branch_map = {
            str(b.softech_branch_id).strip(): b
            for b in Branch.objects.live()
        }

        # ── (erp_reference, supplying branch) → TransferRequest lookup ────────
        # Only 'sent_to_erp' and 'completed' transfers have a valid erp_reference. Docnumbers
        # repeat per (branch, doctype), so a link also needs both branches (P-33 (c), linking.py).
        from apps.transits import linking
        tr_index = linking.build_index(TransferRequest.objects.filter(
            status__in=('sent_to_erp', 'completed'),
            erp_reference__gt='',
        ).select_related('supplying_branch', 'requesting_branch'))

        # ── Fetch SOFTECH headers ─────────────────────────────────────────────
        since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        cur   = conn.cursor()

        try:
            if single_doc:
                # docnumber is DECIMAL in Sybase — pass an int (CHAR→DECIMAL
                # implicit conversion is refused).
                try:
                    single_param = int(float(single_doc))
                except (ValueError, TypeError):
                    single_param = single_doc
                sql = (
                    "SELECT sm.docnumber, sm.doccode, sm.branchcode, sm.docdate, "
                    "sm.docvalue, sm.usercode, sm.storecode, sm.cust_branch_code "
                    "FROM SOFTECHDB9.dbo.stktransm sm "
                    "WHERE sm.doccode = '125' AND sm.docnumber = ?"
                )
                params = [single_param]
                if single_date:
                    # bound the scan around the known date → docdate index
                    sql += ' AND sm.docdate >= ? AND sm.docdate <= ?'
                    import datetime as _dt
                    d = _dt.date.fromisoformat(single_date)
                    params += [(d - _dt.timedelta(days=3)).isoformat(),
                               (d + _dt.timedelta(days=3)).isoformat()]
                cur.execute(sql, params)
            else:
                cur.execute(_QUERY_TRANSIT_HEADERS, [since])
            rows = cur.fetchall() or []
        except Exception as exc:
            logger.error('[sync_in_transit] stktransm query failed: %s', exc)
            return stats
        finally:
            try:
                cur.close()
            except Exception:
                pass

        logger.info('[sync_in_transit] %d headers fetched from SOFTECH', len(rows))

        # Final documents in the window: answered from the cache unless this is a
        # full pass. received = SOFTECH receipt recorded and no discrepancy.
        finals = {}
        if not full:
            for tt in (InTransitTransfer.objects
                       .filter(Q(transit_status='force_closed')
                               | (Q(transit_status='received', has_discrepancy=False)
                                  & ~Q(erp_receipt_doc_number='') & ~Q(items_snapshot=[])))
                       .filter(issue_date__gte=since)):
                finals[(tt.erp_doc_number, tt.erp_supplying_branch_code)] = tt

        # (doc_num, supply_code) keys handled by the header-window loop below —
        # so the wide re-check pass afterwards can skip them (no double work).
        processed_keys: set = set()

        # ── Process each document ─────────────────────────────────────────────
        for hdr in rows:
            try:
                raw_doc = hdr[0]
                try:
                    doc_num = str(int(float(str(raw_doc))))
                except (ValueError, TypeError):
                    doc_num = str(raw_doc).strip()

                supply_code = str(hdr[2] or '').strip()
                processed_keys.add((doc_num, supply_code))
                raw_date    = hdr[3]

                if isinstance(raw_date, datetime.datetime):
                    issue_date = raw_date.date()
                elif isinstance(raw_date, datetime.date):
                    issue_date = raw_date
                else:
                    try:
                        issue_date = datetime.date.fromisoformat(str(raw_date)[:10])
                    except Exception:
                        stats['skipped'] += 1
                        continue

                doc_value  = _safe_decimal(hdr[4])
                user_code  = str(hdr[5] or '').strip()
                store_code = str(hdr[6] or '').strip()
                # Authoritative destination from the 125 header itself
                recv_code  = str(hdr[7] or '').strip() if len(hdr) > 7 else ''

                final = finals.get((doc_num, supply_code))
                if final is not None and recv_code in ('', final.erp_receiving_branch_code):
                    # Final and unchanged header → no receipt / line queries; the
                    # upsert below only refreshes local computed fields.
                    stats['final_cached'] += 1
                    received_date = final.erp_received_date
                    receipt_doc = final.erp_receipt_doc_number
                    items_data = final.items_snapshot
                    item_count, total_qty = final.item_count, final.total_quantity
                    received_items = []
                    t_status = final.transit_status
                else:
                    t_status = None

                if t_status is None:
                    # ── Detect receipt: the 25-doc at the destination whose
                    #    docnumber2 points back at this 125 ─────────────────────
                    try:
                        received_date, receipt_doc = self._detect_receipt(
                            conn, doc_num, supply_code, recv_code, issue_date
                        )
                    except ReceiptCheckError:
                        # Unknown — leave the stored record exactly as it is.
                        stats['receipt_check_failed'] += 1
                        continue

                    # ── Get line items (issued / 125 side) ────────────────────
                    items_data, item_count, total_qty = self._fetch_items(
                        conn, doc_num, supply_code, branch_map, doccode='125'
                    )

                    # ── Reconcile against the receipt (25) document's own lines
                    received_items = []
                    if received_date and receipt_doc:
                        received_items = self._fetch_received_items(
                            conn, receipt_doc, recv_code, branch_map)

                # ── Determine transit status ──────────────────────────────────
                if t_status is not None:
                    pass   # final document answered from the cache
                elif received_date and receipt_doc:
                    # Only reconcile when we actually fetched the 25-side lines;
                    # an empty fetch must NOT be read as "everything missing".
                    if received_items:
                        recon = compute_reconciliation(items_data, received_items)
                        t_status = 'erp_mismatch' if recon['has_discrepancy'] else 'received'
                    else:
                        t_status = 'received'
                else:
                    t_status = 'in_transit'
                    received_date = None
                    receipt_doc = ''

                # ── Cancellation window ───────────────────────────────────────
                cancel_expires = issue_date + datetime.timedelta(
                    days=_get_cancel_window()
                )

                # ── Upsert (identity = docnumber + supplying branch) ──────────
                with transaction.atomic():
                    existing = InTransitTransfer.objects.filter(
                        erp_doc_number=doc_num,
                        erp_supplying_branch_code=supply_code,
                    ).first()

                    if existing:
                        changed = False
                        prev_status = existing.transit_status

                        # Only update ERP-derived fields; leave local-only fields intact.
                        # A local receipt («تسجيل الاستلام») stands until SOFTECH's own
                        # receipt (doc 25) appears — no 25 yet must not undo it; once the
                        # 25 exists, SOFTECH's result (received / erp_mismatch) wins.
                        keep_local_receipt = (existing.manually_received_at is not None
                                              and t_status == 'in_transit')
                        if existing.transit_status not in ('force_closed',):
                            if existing.transit_status != t_status and not keep_local_receipt:
                                existing.transit_status = t_status
                                changed = True
                            # Receiver is authoritative from the 125 header —
                            # corrects rows polluted by the old same-docnumber
                            # guess (unrelated doc types at other branches).
                            if recv_code and existing.erp_receiving_branch_code != recv_code:
                                existing.erp_receiving_branch_code = recv_code
                                existing.receiving_branch = branch_map.get(recv_code)
                                changed = True
                            if existing.issue_date != issue_date:
                                existing.issue_date = issue_date
                                changed = True
                            if received_date and existing.erp_received_date != received_date:
                                existing.erp_received_date = received_date
                                changed = True
                            if receipt_doc and existing.erp_receipt_doc_number != receipt_doc:
                                existing.erp_receipt_doc_number = receipt_doc
                                changed = True
                            if doc_value and existing.doc_value != doc_value:
                                existing.doc_value = doc_value
                                changed = True
                            # Compare full snapshots (not just the count) so
                            # enrichment backfills (expiry/batch) reach records
                            # synced before those columns were fetched.
                            if items_data and existing.items_snapshot != items_data:
                                existing.item_count = item_count
                                existing.total_quantity = total_qty
                                existing.items_snapshot = items_data
                                changed = True
                            # Reconcile 125↔25 once the receiving side exists
                            if received_items:
                                existing.apply_reconciliation(received_items)
                            elif t_status == 'in_transit' and (
                                existing.erp_received_date
                                or existing.received_items_snapshot
                                or existing.has_discrepancy
                            ):
                                # No real 25-receipt exists — clear the FALSE
                                # receipt data the old heuristic recorded.
                                existing.erp_received_date = None
                                existing.erp_receipt_doc_number = ''
                                existing.received_items_snapshot = []
                                existing.reconciliation = {}
                                existing.has_discrepancy = False
                                changed = True

                        existing.last_synced_at = timezone.now()
                        existing.refresh_computed_fields()
                        existing.save()

                        if changed:
                            stats['updated'] += 1
                            InTransitAuditEvent.log(
                                existing, 'synced',
                                detail=f'ERP sync — status={t_status}'
                            )
                        else:
                            stats['skipped'] += 1

                        # First-time discrepancy detection → alert
                        if t_status == 'erp_mismatch' and prev_status != 'erp_mismatch':
                            self._notify_mismatch(existing)

                    else:
                        # New record
                        supply_branch = branch_map.get(supply_code)
                        recv_branch   = branch_map.get(recv_code) if recv_code else None

                        # Try to link to existing TransferRequest
                        linked_tr, link_reason = linking.match(tr_index, doc_num, supply_code,
                                                               recv_code, issue_date)

                        tt = InTransitTransfer(
                            erp_doc_number             = doc_num,
                            erp_doc_code               = '125',
                            erp_supplying_branch_code  = supply_code,
                            erp_receiving_branch_code  = recv_code or '',
                            erp_receipt_doc_number     = receipt_doc or '',
                            erp_user_code              = user_code,
                            erp_store_code             = store_code,
                            issue_date                 = issue_date,
                            erp_received_date          = received_date,
                            cancellation_expires_at    = cancel_expires,
                            supplying_branch           = supply_branch,
                            receiving_branch           = recv_branch,
                            linked_request             = linked_tr,
                            doc_value                  = doc_value,
                            item_count                 = item_count,
                            total_quantity             = total_qty,
                            items_snapshot             = items_data,
                            transit_status             = t_status,
                            last_synced_at             = timezone.now(),
                        )
                        if received_items:
                            tt.apply_reconciliation(received_items)
                        tt.refresh_computed_fields()
                        tt.save()

                        InTransitNote.log_system(
                            tt,
                            f'تم اكتشاف المستند {doc_num} في SOFTECH (doccode=125) '
                            f'من الفرع {supply_code}',
                        )
                        InTransitAuditEvent.log(tt, 'synced', detail='First discovered in ERP sync')
                        if link_reason == 'ambiguous':
                            InTransitAuditEvent.log(tt, 'ambiguous_link', detail=(
                                f'More than one transfer request has reference {doc_num} from branch '
                                f'{supply_code} to {recv_code or "?"} — not linked'))

                        if linked_tr:
                            InTransitAuditEvent.log(
                                tt, 'linked',
                                detail=f'ربط تلقائي بطلب {linked_tr.request_number}',
                            )

                        if t_status == 'erp_mismatch':
                            self._notify_mismatch(tt)

                        stats['created'] += 1

            except Exception as exc:
                logger.warning(
                    '[sync_in_transit] Error processing doc %s: %s',
                    hdr[0] if hdr else '?', exc, exc_info=True,
                )
                stats['errors'] += 1

        # ── Wide receipt re-check ─────────────────────────────────────────────
        # The header scan above only covers the recent `days` window, so a doc
        # RECEIVED after it aged out of that window would stay 'in_transit'
        # forever. Re-check EVERY still-open record (any age) for a receipt now.
        # Skipped in single-doc debug mode.
        if not single_doc:
            self._recheck_open_transfers(conn, branch_map, processed_keys, stats)

        if stats['receipt_check_failed']:
            logger.error('[sync_in_transit] %d receipt checks failed — those transfers '
                         'were left unchanged and not alerted', stats['receipt_check_failed'])

        # ── Fire alerts for overdue in-transit transfers ──────────────────────
        self._fire_alerts(verified_since=run_started)
        self._fire_local_receipt_alerts()

        return stats

    def _recheck_open_transfers(self, conn, branch_map: dict,
                                processed_keys: set, stats: dict):
        """
        Re-detect receipts for open 'in_transit' records of ANY age — closing the
        gap left by the recent-only header scan. For each open record not already
        handled this run, run _detect_receipt; if a real 25-receipt now exists,
        fetch its lines, reconcile, and flip the status to received/erp_mismatch.

        Orphan/duplicate 125 docs (no 25 ever links back to them) correctly stay
        'in_transit' — there is genuinely no receipt. READ-ONLY on Sybase.
        """
        from django.db import transaction
        from apps.transits.models import (
            InTransitAuditEvent, InTransitTransfer, compute_reconciliation,
        )

        # Open = not yet received in SOFTECH: still in transit, or received locally
        # and awaiting the 25 document (so a late 25 still reconciles it).
        open_qs = (
            InTransitTransfer.objects
            .filter(Q(transit_status='in_transit')
                    | Q(manually_received_at__isnull=False, erp_receipt_doc_number=''))
            .exclude(transit_status='force_closed')
            .exclude(erp_receiving_branch_code='')
        )
        rechecked = resolved = 0
        for tt in open_qs.iterator():
            key = (tt.erp_doc_number, tt.erp_supplying_branch_code)
            if key in processed_keys:
                continue   # already handled by the header-window loop
            rechecked += 1
            try:
                try:
                    received_date, receipt_doc = self._detect_receipt(
                        conn, tt.erp_doc_number, tt.erp_supplying_branch_code,
                        tt.erp_receiving_branch_code, tt.issue_date,
                    )
                except ReceiptCheckError:
                    stats['receipt_check_failed'] += 1
                    continue   # unknown — unchanged, and not verified for alerts
                if not (received_date and receipt_doc):
                    # Verified still un-received (or orphan doc) → eligible for alerts.
                    InTransitTransfer.objects.filter(pk=tt.pk).update(
                        last_synced_at=timezone.now())
                    continue

                received_items = self._fetch_received_items(
                    conn, receipt_doc, tt.erp_receiving_branch_code, branch_map)
                if received_items:
                    recon = compute_reconciliation(tt.items_snapshot, received_items)
                    new_status = 'erp_mismatch' if recon['has_discrepancy'] else 'received'
                else:
                    new_status = 'received'

                with transaction.atomic():
                    prev = tt.transit_status
                    tt.transit_status         = new_status
                    tt.erp_received_date      = received_date
                    tt.erp_receipt_doc_number = receipt_doc
                    if received_items:
                        tt.apply_reconciliation(received_items)
                    tt.last_synced_at = timezone.now()
                    tt.refresh_computed_fields()
                    tt.save()
                    InTransitAuditEvent.log(
                        tt, 'synced',
                        detail=f'wide re-check — receipt {receipt_doc} found → {new_status}',
                    )
                    if new_status == 'erp_mismatch' and prev != 'erp_mismatch':
                        self._notify_mismatch(tt)
                resolved += 1
                stats['updated'] += 1
            except Exception as exc:
                logger.warning('[sync_in_transit] re-check failed doc=%s: %s',
                               tt.erp_doc_number, exc)
                stats['errors'] += 1

        logger.info('[sync_in_transit] wide re-check: %d open re-checked, %d newly received',
                    rechecked, resolved)

    def _detect_receipt(self, conn, doc_num: str, supply_code: str,
                        recv_code: str, issue_date):
        """
        Find the REAL receipt: a doccode='25' header at the destination branch
        whose docnumber2 points back at this 125's docnumber (and whose
        cust_branch_code is the sender). The receipt has its OWN docnumber.

        Returns (received_date, receipt_doc_number), or (None, '') when the query
        ran and found no receipt. Raises ReceiptCheckError when the query could
        not run (after one reconnect + retry) — the caller must treat that as
        "unknown", never as "not received".

        NOTE the old heuristic (any stktrans row sharing the docnumber at
        another branch) was WRONG — docnumbers collide across doc types and
        branches, which produced false receivers/receipts (e.g. doc 103486).

        ABSOLUTE RULE: SELECT ONLY on Sybase.
        """
        self._receipt_docs = []
        if not recv_code:
            return None, ''
        try:
            doc_param = int(doc_num)
        except (ValueError, TypeError):
            doc_param = doc_num
        params = [recv_code, supply_code, doc_param, issue_date.isoformat()]

        if self._receipt_failures_in_a_row >= RECEIPT_FAILURE_BREAKER:
            raise ReceiptCheckError('SOFTECH treated as down for the rest of this run')
        try:
            rows = self._query_receipt(conn, params)
        except Exception as exc:
            logger.warning('[sync_in_transit] _detect_receipt failed doc=%s: %s — '
                           'reconnecting and retrying once', doc_num, exc)
            try:
                if hasattr(conn, 'reconnect'):
                    conn.reconnect()
                rows = self._query_receipt(conn, params)
            except Exception as exc2:
                self._receipt_failures_in_a_row += 1
                logger.warning('[sync_in_transit] _detect_receipt retry failed doc=%s: %s',
                               doc_num, exc2)
                raise ReceiptCheckError(str(exc2)) from exc2
        self._receipt_failures_in_a_row = 0

        try:
            if not rows:
                return None, ''

            # RD-6: one 125 can be received in several 25 documents (partial / split receipts).
            # Report the latest as the "receipt doc", but remember every matched doc so the
            # received lines are SUMMED across all of them (_fetch_received_items).
            self._receipt_docs = []
            for r in rows:
                try:
                    self._receipt_docs.append(str(int(float(str(r[0])))))
                except (ValueError, TypeError):
                    self._receipt_docs.append(str(r[0]).strip())
            best = max(rows, key=lambda r: str(r[1] or ''))
            raw_doc, raw_date = best[0], best[1]
            try:
                receipt_doc = str(int(float(str(raw_doc))))
            except (ValueError, TypeError):
                receipt_doc = str(raw_doc).strip()

            recv_date = None
            if isinstance(raw_date, datetime.datetime):
                recv_date = raw_date.date()
            elif isinstance(raw_date, datetime.date):
                recv_date = raw_date
            else:
                try:
                    recv_date = datetime.date.fromisoformat(str(raw_date)[:10])
                except (ValueError, TypeError):
                    pass

            return recv_date, receipt_doc

        except Exception as exc:
            # The receipt row exists but couldn't be parsed — unknown, not "not received".
            raise ReceiptCheckError(f'unparseable receipt row: {exc}') from exc

    def _fetch_received_items(self, conn, receipt_doc, recv_code, branch_map):
        """RD-6: lines of EVERY 25 document matched to the current 125 (see _detect_receipt),
        concatenated — compute_reconciliation sums them per item, so remaining qty per line is
        125 qty − Σ matched 25 lines. Falls back to the single `receipt_doc`."""
        docs = list(getattr(self, '_receipt_docs', None) or [])
        if receipt_doc and receipt_doc not in docs:
            docs.append(receipt_doc)
        out = []
        for d in docs:
            items, _, _ = self._fetch_items(conn, d, recv_code, branch_map, doccode='25')
            out.extend(items or [])
        return out

    @staticmethod
    def _query_receipt(conn, params):
        cur = conn.cursor()
        try:
            cur.execute(_QUERY_RECEIPT, params)
            return cur.fetchall() or []
        finally:
            try:
                cur.close()
            except Exception:
                pass

    def _fetch_items(self, conn, doc_num: str, branch_code: str,
                     branch_map: dict, doccode: str = '125'):
        """
        Fetch line items of ONE document side from stktrans, identified by
        (docnumber, branch, doccode) — the doccode filter prevents pulling
        lines from unrelated same-numbered documents.
        Resolves itemname from local catalog.

        A single item may span MULTIPLE stktrans rows (one per batch/expiry) —
        those rows are AGGREGATED into one snapshot entry: quantities and costs
        summed, earliest expiry kept for FEFO, distinct batches collected. The
        previous version dropped every row after the first, which undercounted
        both quantity and value (e.g. doc 103289: 3 pens across 2 batches were
        shown as 1). item_count therefore stays = distinct items.

        Returns (items_list, item_count, total_quantity).
        """
        items = []
        total_qty_raw = 0

        try:
            try:
                doc_param = int(doc_num)
            except (ValueError, TypeError):
                doc_param = doc_num

            rows = []
            for query in (_QUERY_ITEMS, _QUERY_ITEMS_LEGACY):
                cur = conn.cursor()
                try:
                    cur.execute(query, [doc_param, branch_code, doccode])
                    rows = cur.fetchall() or []
                    break
                except Exception as exc:
                    if query is _QUERY_ITEMS:
                        logger.warning(
                            '[sync_in_transit] rich items query failed doc=%s '
                            '(falling back to legacy columns): %s', doc_num, exc,
                        )
                        continue
                    raise
                finally:
                    try:
                        cur.close()
                    except Exception:
                        pass

            if not rows:
                return [], 0, None

            # Resolve itemnames from local catalog in bulk
            item_codes = list({str(r[0] or '').strip() for r in rows if r[0]})
            name_map = _get_item_names(item_codes)

            # Aggregate rows by itemcode (each row = one batch/expiry).
            agg = {}
            order = []
            for row in rows:
                icode = str(row[0] or '').strip()
                if not icode:
                    continue

                qty  = _safe_float(row[1]) or 0.0
                cost = _safe_float(row[2]) or 0.0
                total_qty_raw += qty

                expiry = _safe_date_iso(row[5]) if len(row) > 5 else None
                batch  = (str(row[6]).strip() if len(row) > 6 and row[6] else None)

                entry = agg.get(icode)
                if entry is None:
                    entry = {
                        'itemcode':      icode,
                        'itemname':      name_map.get(icode, icode),
                        'qty':           0.0,
                        'unit_cost':     0.0,
                        'extended_cost': 0.0,
                        'batch':         None,
                        'expiry':        None,
                        'near_expiry':   False,
                        'batches':       [],   # per-batch detail (FEFO / audit)
                    }
                    agg[icode] = entry
                    order.append(icode)

                entry['qty']           += qty
                entry['extended_cost'] += cost
                # earliest expiry wins (FEFO); near_expiry if ANY batch is close
                if expiry and (entry['expiry'] is None or expiry < entry['expiry']):
                    entry['expiry'] = expiry
                entry['near_expiry'] = entry['near_expiry'] or _is_near_expiry(expiry)
                # ONE entry per raw stktrans row (batch line) — complete, so the
                # detail view can list batches on separate lines like SOFTECH.
                entry['batches'].append({
                    'batch':         batch,
                    'expiry':        expiry,
                    'qty':           qty,
                    'unit_cost':     round(cost / qty, 4) if qty else 0,
                    'extended_cost': cost,
                    'near_expiry':   _is_near_expiry(expiry),
                })

            items = []
            for icode in order:
                e = agg[icode]
                q = e['qty']
                e['unit_cost'] = round(e['extended_cost'] / q, 4) if q else 0
                # scalar batch = distinct non-null batch numbers joined (usually 1)
                names = [b['batch'] for b in e['batches'] if b['batch']]
                seen_names, uniq = set(), []
                for n in names:
                    if n not in seen_names:
                        seen_names.add(n); uniq.append(n)
                e['batch'] = ' / '.join(uniq) if uniq else None
                items.append(e)

            return items, len(items), _safe_decimal(total_qty_raw)

        except Exception as exc:
            logger.warning('[sync_in_transit] _fetch_items failed doc=%s: %s', doc_num, exc)
            return [], 0, None

    def _notify_mismatch(self, transfer):
        """
        Fire a one-off alert when a 125↔25 discrepancy is first detected.
        Notifies the receiving branch, the supplying branch, and HQ admins.
        Logs an audit event + an alert note. Non-fatal.
        """
        from apps.transits.models import InTransitAuditEvent, InTransitNote

        recon = transfer.reconciliation or {}
        n_missing = len(recon.get('missing_items', []))
        n_qty     = len(recon.get('qty_diffs', []))
        n_extra   = len(recon.get('extra_items', []))
        value_diff = recon.get('value_diff', 0)

        body = (
            f'تباين بين الصرف (125) والاستلام (25) للمستند {transfer.erp_doc_number}: '
            f'{n_missing} صنف ناقص، {n_qty} فرق كمية، {n_extra} صنف زائد، '
            f'فرق القيمة {value_diff} ج.م.'
        )

        from apps.notifications.models import Notification
        for branch in (transfer.receiving_branch, transfer.supplying_branch):
            if not branch:
                continue
            try:
                Notification.send_to_branch(
                    branch=branch,
                    notification_type='transit_mismatch',
                    title=f'⚠️ تباين تحويل — {transfer.erp_doc_number}',
                    body=body,
                    dedup_key=f'transit_mismatch_{transfer.id}',
                    include_admins=True,
                )
            except Exception as exc:
                logger.warning('[sync_in_transit] mismatch notification failed: %s', exc)

        try:
            InTransitNote.objects.create(
                transfer=transfer, note_type='alert',
                body=f'🔔 {body}', created_by=None,
            )
            InTransitAuditEvent.log(
                transfer, 'alert_sent',
                detail=f'erp_mismatch: missing={n_missing}, qty_diff={n_qty}, '
                       f'extra={n_extra}, value_diff={value_diff}',
            )
        except Exception:
            pass

    def _fire_alerts(self, verified_since=None):
        """
        `verified_since`: only alert transfers whose "not received" status was
        confirmed against SOFTECH at/after this time (this run). A transfer whose
        receipt check failed is unknown — it must not alert.

        Scan in-transit records and fire notifications for:
        - day 4:  warning (first reminder)
        - day 7:  high priority alert
        - day 14: critical escalation

        P-55 Part B: people get ONE DIGEST per receiving branch per day (count + oldest
        age + deep link) — to that branch's managers (pharmacist / supervisor) and the
        HQ coordinators (SystemSetting `transit_digest_recipients`, default all admins) —
        instead of one notification per transfer per person per day. The per-transfer
        note, audit event and alert guard fields are still written.

        Each transfer is alerted at its SINGLE highest applicable level, at most
        once per calendar day (guarded by last_alert_level/last_alert_sent_at, and
        by dedup_once on the day-scoped dedup_key). Transfers older than
        transit_alert_max_days are treated as dead data and skipped so they stop
        re-notifying forever — EXCEPT docs issued 2026+, which are real open
        transfers kept surfaced until received (exempt from the age ceiling).

        NOTE: thresholds are ordered HIGHEST-first and we break on the first match.
        The previous version looped all three thresholds independently and each
        iteration overwrote last_alert_level, which defeated the per-day guard and
        made a >=14-day transfer fire all three alert types on every run.
        """
        from django.db.models import Q
        from apps.transits.models import InTransitAuditEvent, InTransitNote, InTransitTransfer

        today = datetime.date.today()
        max_days = _get_alert_max_days()

        thresholds = [
            (14, 'd14', 'critical',
             lambda t: f'🚨 حرج: تحويل {t.erp_doc_number} عالق منذ {t.days_in_transit} يوم — يحتاج تدخلاً فورياً',
             'transit_critical'),
            (7,  'd7', 'high',
             lambda t: f'تنبيه عاجل: تحويل {t.erp_doc_number} في النقل منذ {t.days_in_transit} يوم — تأخر الاستلام',
             'transit_overdue'),
            (4,  'd4', 'warning',
             lambda t: f'تحويل {t.erp_doc_number} في النقل منذ {t.days_in_transit} يوم — يرجى المتابعة',
             'transit_approaching_cancel'),
        ]

        # Age ceiling (max_days) stops ancient legacy data from re-notifying
        # forever — BUT docs issued 2026+ are real open transfers we must keep
        # surfacing until received, so they are exempt from the ceiling.
        qs = InTransitTransfer.objects.filter(
            transit_status='in_transit',
            days_in_transit__gte=4,
        ).filter(
            Q(days_in_transit__lte=max_days) | Q(issue_date__year__gte=2026)
        ).select_related('supplying_branch', 'receiving_branch')
        if verified_since is not None:
            qs = qs.filter(last_synced_at__gte=verified_since)

        digest = {}   # receiving branch → [(transfer, level), ...]
        for transfer in qs:
            # Pick the single highest threshold this transfer has reached.
            for days_threshold, level, alert_label, body_fn, notif_type in thresholds:
                if transfer.days_in_transit >= days_threshold:
                    break
            else:
                continue

            # Skip if we already sent this level today
            if (
                transfer.last_alert_level == level
                and transfer.last_alert_sent_at
                and transfer.last_alert_sent_at.date() == today
            ):
                continue

            body = body_fn(transfer)
            target_branch = transfer.receiving_branch or transfer.supplying_branch
            if target_branch:
                digest.setdefault(target_branch, []).append((transfer, notif_type))

            # Note + audit event only when the level changes; the digest and
            # counters still run daily (data lifecycle stage 3).
            if transfer.last_alert_level != level:
                InTransitNote.objects.create(
                    transfer=transfer,
                    note_type='alert',
                    body=f'🔔 تنبيه تلقائي ({alert_label}): {body}',
                    created_by=None,
                )
                InTransitAuditEvent.log(
                    transfer, 'alert_sent',
                    detail=f'level={level}, days={transfer.days_in_transit}',
                )

            transfer.last_alert_level   = level
            transfer.last_alert_sent_at = timezone.now()
            transfer.alert_notification_count += 1
            transfer.save(update_fields=[
                'last_alert_level', 'last_alert_sent_at',
                'alert_notification_count', 'updated_at',
            ])

        for branch, rows in digest.items():
            try:
                self._send_branch_digest(branch, rows, today)
            except Exception as exc:
                logger.warning('[sync_in_transit] digest for branch %s failed: %s', branch.pk, exc)

    _DIGEST_RANK = {'transit_approaching_cancel': 0, 'transit_overdue': 1, 'transit_critical': 2}
    DIGEST_BRANCH_ROLES = ('pharmacist', 'supervisor')

    @classmethod
    def _digest_recipients(cls, branch):
        """The branch's managers + the HQ transfers coordinators."""
        from apps.users.models import StaffProfile
        try:
            from apps.config.models import SystemSetting
            coordinator_ids = SystemSetting.get('transit_digest_recipients')
        except Exception:
            coordinator_ids = None
        managers = StaffProfile.objects.filter(branch=branch, is_active=True,
                                               role__in=cls.DIGEST_BRANCH_ROLES)
        if isinstance(coordinator_ids, list) and coordinator_ids:
            hq = StaffProfile.objects.filter(pk__in=coordinator_ids, is_active=True)
        else:
            hq = StaffProfile.objects.filter(role='admin', is_active=True)
        seen, out = set(), []
        for staff in list(managers.select_related('branch')) + list(hq.select_related('branch')):
            if staff.pk not in seen:
                seen.add(staff.pk)
                out.append(staff)
        return out

    def _send_branch_digest(self, branch, rows, today):
        from apps.notifications.models import Notification
        notif_type = max((t for _, t in rows), key=self._DIGEST_RANK.get)
        oldest = max(t.days_in_transit for t, _ in rows)
        name = branch.name_ar or branch.name
        title = f'🚛 {len(rows)} تحويل في انتظار الاستلام — {name}'
        docs = '، '.join(str(t.erp_doc_number) for t, _ in sorted(rows, key=lambda r: -r[0].days_in_transit)[:10])
        body = (f'{len(rows)} تحويل لفرع {name} لسه ما اتسجّلش استلامه في SOFTECH — أقدمها من {oldest} يوم. '
                f'سجّل مستند الاستلام (25) في SOFTECH. المستندات: {docs}. '
                f'/transits?status=in_transit&branch={branch.pk}')
        sent = 0
        for staff in self._digest_recipients(branch):
            if Notification.send_to_user(staff, notif_type, title, body,
                                         dedup_key=f'transit_digest_{branch.pk}_{today.isoformat()}',
                                         dedup_once=True):
                sent += 1
        return sent


    def _fire_local_receipt_alerts(self):
        """
        Transfers received LOCALLY («تسجيل الاستلام») whose SOFTECH receipt (doc 25)
        still hasn't appeared after `transit_local_receipt_alert_days` days (default 3):
        the goods are on the shelf but SOFTECH stock is wrong until the 25 is recorded.
        Notify the receiving branch (+ admins) at most once a day per transfer, with a
        note + audit entry — the same guard fields as the in-transit alerts (level
        'local'; those levels no longer apply once received).
        Nothing is written to SOFTECH.
        """
        from apps.transits.models import InTransitAuditEvent, InTransitNote, InTransitTransfer

        days = _get_local_receipt_alert_days()
        if days <= 0:
            return 0
        now = timezone.now()
        today = timezone.localdate()
        qs = (InTransitTransfer.objects
              .filter(transit_status='received', manually_received_at__isnull=False,
                      erp_received_date__isnull=True,
                      manually_received_at__lte=now - datetime.timedelta(days=days))
              .select_related('supplying_branch', 'receiving_branch'))
        sent = 0
        for transfer in qs:
            if (transfer.last_alert_level == 'local' and transfer.last_alert_sent_at
                    and timezone.localdate(transfer.last_alert_sent_at) == today):
                continue
            waited = (now - transfer.manually_received_at).days
            body = (f'تحويل {transfer.erp_doc_number} اتسجّل استلامه هنا من {waited} يوم '
                    f'ولسه مستند الاستلام (25) مش متسجّل في SOFTECH — سجّله في SOFTECH '
                    f'عشان رصيد المخزون يبقى صحيح.')
            try:
                from apps.notifications.models import Notification
                branch = transfer.receiving_branch or transfer.supplying_branch
                if branch:
                    Notification.send_to_branch(
                        branch=branch,
                        notification_type='transit_overdue',
                        title=f'⏳ استلام غير مؤكَّد في SOFTECH — {transfer.erp_doc_number}',
                        body=body,
                        dedup_key=f'transit_local_unconfirmed_{transfer.id}_{today.isoformat()}',
                        include_admins=True,
                        dedup_once=True,
                    )
            except Exception as exc:
                logger.warning('[sync_in_transit] local-receipt alert failed: %s', exc)
            if transfer.last_alert_level != 'local':
                InTransitNote.objects.create(transfer=transfer, note_type='alert',
                                             body=f'🔔 تنبيه تلقائي: {body}', created_by=None)
                InTransitAuditEvent.log(transfer, 'alert_sent',
                                        detail=f'level=local, days_since_local_receipt={waited}')
            transfer.last_alert_level = 'local'
            transfer.last_alert_sent_at = now
            transfer.alert_notification_count += 1
            transfer.save(update_fields=['last_alert_level', 'last_alert_sent_at',
                                         'alert_notification_count', 'updated_at'])
            sent += 1
        return sent


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_local_receipt_alert_days() -> int:
    """Days a LOCAL receipt may wait for SOFTECH's doc 25 before alerting
    (SystemSetting transit_local_receipt_alert_days, default 3; 0 = off)."""
    try:
        from apps.config.models import SystemSetting
        return int(SystemSetting.get('transit_local_receipt_alert_days', 3))
    except Exception:
        return 3


def _get_cancel_window() -> int:
    """Read SOFTECH cancellation window from SystemSetting or use default (5 days)."""
    try:
        from apps.config.models import SystemSetting
        return int(SystemSetting.get('transit_cancel_window_days', 5))
    except Exception:
        return 5


def _get_alert_max_days() -> int:
    """Upper age bound for transit alerting (SystemSetting or default 21 days).

    Beyond this a transfer is treated as abandoned/dead ERP data, not an
    actionable alert — so it stops re-notifying every run forever. Set very high
    to effectively disable the cap.
    """
    try:
        from apps.config.models import SystemSetting
        return int(SystemSetting.get('transit_alert_max_days', 21))
    except Exception:
        return 21


def _get_item_names(item_codes: list) -> dict:
    """Bulk-resolve itemcode → itemname from local catalog."""
    if not item_codes:
        return {}
    try:
        from apps.catalog.models import Item
        return dict(
            Item.objects.filter(softech_id__in=item_codes)
            .values_list('softech_id', 'name')
        )
    except Exception:
        return {}


def _safe_date_iso(val):
    """Sybase date/datetime/str → 'YYYY-MM-DD' or None."""
    if not val:
        return None
    if isinstance(val, datetime.datetime):
        return val.date().isoformat()
    if isinstance(val, datetime.date):
        return val.isoformat()
    try:
        return datetime.date.fromisoformat(str(val)[:10]).isoformat()
    except (ValueError, TypeError):
        return None


def _is_near_expiry(expiry_iso) -> bool:
    """True if the ISO expiry string falls within NEAR_EXPIRY_DAYS from today."""
    if not expiry_iso:
        return False
    try:
        exp = datetime.date.fromisoformat(expiry_iso)
    except (ValueError, TypeError):
        return False
    return exp <= datetime.date.today() + datetime.timedelta(days=NEAR_EXPIRY_DAYS)


def _safe_decimal(val):
    if val is None:
        return None
    try:
        from decimal import Decimal
        return Decimal(str(val))
    except Exception:
        return None


def _safe_float(val):
    if val is None:
        return None
    try:
        return float(val)
    except Exception:
        return None

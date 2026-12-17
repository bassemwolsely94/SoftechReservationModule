"""
python manage.py invoice_tag_probe --branch 100 --supplier <personcode> --item <itemcode>          (plan only)
python manage.py invoice_tag_probe --branch 100 --supplier <personcode> --item <itemcode> --run    (ROLLBACK probe)

ROLLBACK-ONLY rehearsal of the D-07 purchase idempotency tag (full audit S-3, decision D-07), modelled on
price_change_probe (D-09): it builds ONE tiny test purchase (1 unit of the nominated item, supplier number
«PROBE-TAG» → docnumber2 = 0, the number-less case the tag exists for) and runs the REAL write batch
(writer._run_write_batch via probe_invoice: BEGIN TRAN → counter holdlock → in-batch vf2 guard → header +
line inserts + native after-save steps → verify → read everything back → ROLLBACK TRAN). It reports:
  * the header's vf2 as read back INSIDE the transaction — must be INV<pk> (the triggers keep it);
  * every column we sent vs what SOFTECH holds, header and line (trigger-set columns listed apart);
  * after the rollback: no document with the tag, and the counter, stock, supplier balance and
    item↔supplier link rows exactly as before (column by column).
Our own temporary SupplierInvoice is created inside a PG transaction that is always rolled back too.

SAFETY
  * Without --run nothing connects: it prints the plan.
  * --run needs INVOICE_WRITER_ENABLED (on the writer instance) AND SOFTECH_PROBES_ENABLED; the batch is
    sent with do_commit=False, so it always ends in ROLLBACK TRAN.
  * The test item is never picked for you (memory pos_test_item_safety): --item is required and is refused
    unless items.itemarchive = '0', not discontinued (itemnomoreuse), purchase allowed (itemtrans3 0/1) and
    not batch-required.
  * It holds the branch counter row (lastdocnumbers holdlock) and the supplier row for the length of the
    batch (well under a second) — run off-peak, from the live root folder, ONLY after the owner says go.
    Not run as of 2026-12-14.
"""
import json
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

PROBE_INVOICE_NUMBER = 'PROBE-TAG'      # no digits → docnumber2 = 0: only the tag can find this document


class _Rollback(Exception):
    pass


def _norm(v):
    """Compare a sent SQL literal with a read-back string: unquote, numbers to 4 dp, dates to the day."""
    if v is None:
        return None
    s = str(v).strip()
    if s.upper() == 'NULL':
        return None
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        s = s[1:-1].replace("''", "'").strip()
    if len(s) >= 10 and s[4:5] == '-' and s[7:8] == '-':
        return s[:10]
    try:
        return str(Decimal(s).quantize(Decimal('0.0001')))
    except Exception:
        return s


def diff_sent(sent: dict, got: dict) -> dict:
    """{'differs': {col: [sent, got]}, 'set_by_softech': {col: got}} — SQL expressions we sent (getdate(),
    @dn, convert(...)) are left out of 'differs'; columns we did not send but SOFTECH filled are listed."""
    got = {str(k).lower(): v for k, v in (got or {}).items()}
    differs, by_softech = {}, {}
    for col, lit in (sent or {}).items():
        lit_s = str(lit)
        if lit_s.startswith('@') or '(' in lit_s:
            continue
        g = got.get(col.lower())
        if _norm(lit_s) != _norm(g) and not (_norm(lit_s) in (None, '') and _norm(g) in (None, '')):
            differs[col] = [_norm(lit_s), _norm(g)]
    sent_cols = {c.lower() for c in (sent or {})}
    for col, g in got.items():
        if col not in sent_cols and g not in (None, ''):
            by_softech[col] = g
    return {'differs': differs, 'set_by_softech': by_softech}


def _row(conn, sql, params):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        r = cur.fetchone()
        if r is None:
            return None
        cols = [d[0].lower() for d in cur.description]
        return {c: (None if v is None else str(v).strip()) for c, v in zip(cols, r)}
    finally:
        cur.close()


def _rows(conn, sql, params):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        cols = [d[0].lower() for d in cur.description]
        return [{c: (None if v is None else str(v).strip()) for c, v in zip(cols, r)} for r in cur.fetchall()]
    finally:
        cur.close()


_COUNTER_SQL = {   # constant SQL per counter column (purchase / return) — no column name from a variable
    'lastdocnumberin_supp': 'SELECT lastdocnumberin_supp FROM lastdocnumbers WHERE branchcode = ?',
    'lastdocnumberout_supp': 'SELECT lastdocnumberout_supp FROM lastdocnumbers WHERE branchcode = ?',
}


def snapshot(conn, branch, store, supplier, item, counter_col):
    """The rows the batch touches, read-only: counter, stock, supplier balance, item↔supplier link."""
    return {
        'lastdocnumbers': _row(conn, _COUNTER_SQL[counter_col], [branch]),
        'stkbal': _row(conn, 'SELECT * FROM stkbal WHERE branchcode = ? AND storecode = ? AND itemcode = ?',
                       [branch, store, item]),
        'personsdata': _row(conn, 'SELECT * FROM personsdata WHERE personcode = ?', [supplier]),
        'itemssuppliers': _rows(conn, 'SELECT * FROM itemssuppliers WHERE itemcode = ? AND suppcode = ?',
                                [item, supplier]),
    }


def check_item(row) -> list:
    """Why a live items row may NOT be used as the probe's test item ([] = usable)."""
    if not row:
        return ['الصنف غير موجود في SOFTECH']
    bad = []
    if str(row.get('itemarchive') or '').strip() != '0':
        bad.append("itemarchive ≠ '0' (صنف مؤرشف)")
    if str(row.get('itemnomoreuse') or '').strip() == '1':
        bad.append('itemnomoreuse = 1 (صنف موقوف)')
    if str(row.get('itemtrans3') or '0').strip() not in ('0', '1'):
        bad.append('itemtrans3 لا يسمح بالشراء')
    if str(row.get('itempartno') or '').strip() == '1':
        bad.append('itempartno = 1 (يحتاج رقم تشغيلة) — اختر صنفاً آخر')
    try:
        if float(row.get('itemcostprice') or 0) <= 0 or float(row.get('itemsaleprice') or 0) <= 0:
            bad.append('سعر التكلفة أو سعر البيع صفر')
    except (TypeError, ValueError):
        bad.append('سعر غير مقروء')
    return bad


class Command(BaseCommand):
    help = 'Rollback probe of the D-07 INV<pk> purchase tag (always ROLLBACK, zero persistence)'

    def add_arguments(self, parser):
        parser.add_argument('--branch', default='100', help='SOFTECH branchcode (default 100 = HQ)')
        parser.add_argument('--supplier', required=True, help='supplier personcode (ptcode 20), owner-nominated')
        parser.add_argument('--item', required=True, help='itemcode of an ACTIVE item, owner-nominated')
        parser.add_argument('--usercode', default='', help='SOFTECH usercode stamped on the probe document')
        parser.add_argument('--run', action='store_true',
                            help='connect and run the rollback probe. Without it: plan only, nothing connects.')

    def handle(self, *args, **o):
        from apps.branches.models import Branch
        from apps.catalog.models import Item
        branch_code, supplier, itemcode = str(o['branch']).strip(), str(o['supplier']).strip(), str(o['item']).strip()
        branch = Branch.objects.filter(softech_branch_id=branch_code).first()
        if branch is None:
            raise CommandError(f'no Branch with softech_branch_id={branch_code}')
        item = Item.objects.filter(softech_id=itemcode).first()
        if item is None:
            raise CommandError(f'item {itemcode} not in our catalog')
        plan = {'branch': branch_code, 'supplier': supplier, 'item': itemcode, 'item_name': item.name,
                'qty': 1, 'invoice_number': PROBE_INVOICE_NUMBER, 'docnumber2': 0,
                'vf2': 'INV<pk of a temporary invoice, rolled back in PG too>', 'commit': False}
        self.stdout.write(json.dumps({'plan': plan}, ensure_ascii=False, indent=2))
        if not o['run']:
            self.stdout.write('Plan only (no --run): nothing connected, nothing written.')
            return
        from apps.invoices import writer
        if not writer.writer_enabled():
            raise CommandError('--run needs INVOICE_WRITER_ENABLED=True on the writer instance (WRITER_INSTANCE).')
        if not getattr(settings, 'SOFTECH_PROBES_ENABLED', False):
            raise CommandError('--run needs SOFTECH_PROBES_ENABLED=True (switch on, run, switch off).')

        report = {}
        try:
            with transaction.atomic():
                report = self._probe(branch, supplier, item, o['usercode'] or '')
                raise _Rollback()                      # our temporary invoice never persists
        except _Rollback:
            pass
        self.stdout.write(json.dumps({'probe': report}, ensure_ascii=False, indent=2, default=str))
        problems = report.get('problems') or []
        if problems:
            raise CommandError('PROBE FAILED: ' + '; '.join(problems))
        self.stdout.write(self.style.SUCCESS('Probe done: tag read back inside the transaction, rolled back, '
                                             'SOFTECH rows unchanged.'))

    def _connect(self, branch):
        from config.sybase import get_branch_connection
        from apps.invoices import writer
        host = (branch.db_host or '') or getattr(settings, 'SYBASE_HOST', '')
        if not host:
            raise CommandError('no branch db_host and no SYBASE_HOST')
        return get_branch_connection(host, branch.db_port or 5000, branch.db_name or 'SOFTECHDB9',
                                     charset=writer._write_charset())

    def _probe(self, branch, supplier, item, usercode):
        from apps.invoices import writer
        from apps.invoices.models import InvoiceLine, SupplierInvoice, VendorProfile
        code = branch.softech_branch_id
        conn = self._connect(branch)
        try:
            # audit PUR-1: only on the branch's own database — elsewhere SOFTECH's triggers post differently
            from config.sybase import node_identity_error
            wrong_node = node_identity_error(conn, code)
            if wrong_node:
                raise CommandError(wrong_node)
            live_item = _row(conn, 'SELECT itemcode, itemname, itemarchive, itemnomoreuse, itemtrans3, itempartno, '
                                   'itemexpiry, itemcostprice, itemsaleprice FROM items WHERE itemcode = ?', [item.softech_id])
            bad = check_item(live_item)
            if bad:
                raise CommandError(f'test item {item.softech_id} refused: ' + '; '.join(bad))
            supp = _row(conn, "SELECT personcode, personname FROM personsdata WHERE personcode = ? AND ptcode = '20'",
                        [supplier])
            if not supp:
                raise CommandError(f'supplier {supplier} is not a SOFTECH supplier (personsdata ptcode 20)')
        finally:
            conn.close()

        vendor = VendorProfile.objects.filter(softech_personcode=supplier).first() or VendorProfile.objects.create(
            name=(supp.get('personname') or f'SOFTECH {supplier}')[:200], softech_personcode=supplier)
        inv = SupplierInvoice.objects.create(branch=branch, vendor=vendor, supplier_name=vendor.name[:200],
                                             invoice_number=PROBE_INVOICE_NUMBER, status='confirmed',
                                             notes='[D-07 tag probe — rolled back]')
        cost, public = float(live_item['itemcostprice']), float(live_item['itemsaleprice'])
        expiry = ''
        if str(live_item.get('itemexpiry') or '').strip() == '1':
            from datetime import date
            expiry = date(date.today().year + 2, date.today().month, 1).isoformat()
        InvoiceLine.objects.create(invoice=inv, item=item, manual_name=item.name, quantity=1,
                                   public_price=public, unit_price=cost,
                                   discount_pct=round(max(0.0, (1 - cost / public) * 100), 4),
                                   expiry_date=expiry, is_confirmed=True)
        tag = writer.softech_token(inv)
        store = inv.store_code or code
        counter_col = inv.softech_counter_column

        conn = self._connect(branch)
        try:
            already = writer.lookup_tag(conn, inv)
            if already:
                raise CommandError(f'tag {tag} already on SOFTECH documents {already} — stop and investigate')
            before = snapshot(conn, code, store, supplier, item.softech_id, counter_col)
        finally:
            conn.close()

        res = writer.probe_invoice(inv, confirm=True, usercode=usercode or None, capture=True)
        rb = res.get('readback') or {}

        conn = self._connect(branch)
        try:
            after = snapshot(conn, code, store, supplier, item.softech_id, counter_col)
            tag_after = writer.lookup_tag(conn, inv)
        finally:
            conn.close()

        hdr = rb.get('full_header') or {}
        vf2_in_tran = str((hdr or {}).get('vf2') or '').strip()
        lines = rb.get('full_lines') or []
        row_diffs = {k: {'before': before[k], 'after': after[k]} for k in before if before[k] != after[k]}
        problems = []
        if res.get('error'):
            problems.append(f'probe error: {res["error"]}')
        if not res.get('ok'):
            problems.append('the batch did not verify (hdr/lines/after-save counts) — see readback')
        if rb.get('committed'):
            problems.append('COMMITTED — must never happen in a probe')
        if vf2_in_tran != tag:
            problems.append(f'vf2 read back inside the transaction = {vf2_in_tran!r}, expected {tag!r}')
        if rb.get('existing'):
            problems.append(f'in-batch guard found an existing tagged document {rb.get("existing")}')
        if tag_after:
            problems.append(f'tag still present after rollback on {tag_after}')
        if row_diffs:
            problems.append('SOFTECH rows differ after rollback: ' + ', '.join(row_diffs))
        return {
            'invoice_pk_rolled_back': inv.pk, 'tag': tag, 'vf2_read_back_in_tran': vf2_in_tran,
            'ok': res.get('ok'), 'committed': bool(rb.get('committed')),
            'allocated_docnumber': res.get('allocated_docnumber'),
            'counts': {k: rb.get(k) for k in ('hdr_found', 'lines_found', 'lines_expected', 'err',
                                               'existing', 'existing_count')},
            'header_diff': diff_sent(rb.get('sent_header'), hdr),
            'line_diffs': [diff_sent(s, g) for s, g in zip(rb.get('sent_lines') or [], lines)],
            'supplier_balance_in_tran': rb.get('supplier_balance_in_tran'),
            'tag_after_rollback': tag_after,
            'rows_changed_after_rollback': row_diffs,
            'problems': problems,
        }

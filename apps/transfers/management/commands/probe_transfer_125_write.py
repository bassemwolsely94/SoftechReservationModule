"""
python manage.py probe_transfer_125_write --branch 150 --like-doc 26122 --lines 2 --confirm

ROLLBACK-ONLY rehearsal of a SOFTECH doc 125 «إذن صرف لفرع» (S0 task 4,
docs/superpowers/plans/2026-11-29-branch-transfer-125.md · docs/architecture/42_SOFTECH_DOC125_ANATOMY.md).

It copies the first --lines lines of a native 125 (same receiving branch, qty 1 pack, the nearest-expiry lot
that still holds stock), runs the real insert batch on the branch's own server with commit=False
(writer_125._write_tx — the batch ends in ROLLBACK, always), and reports:
  · the read-back rows vs the builder's rows, column by column;
  · stkbal / stkbalexpiry / lastdocnumbers.lastdocnumberout before and after the inserts, INSIDE the
    transaction — what the hidden triggers did;
  · a re-read after the rollback: no document, stock and counter unchanged.
Needs SOFTECH_PROBES_ENABLED (switch on, run, switch off) and --confirm. Never commits.
"""
import json
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.transfers import softech_125 as S
from apps.transfers import writer_125 as W


def _n(v):
    """Normalise for comparison: numbers to 5 dp, dates to the day, text stripped."""
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    s = str(v).strip()
    if len(s) >= 10 and s[4] == '-' and s[7] == '-':
        return s[:10]
    try:
        return str(Decimal(s).quantize(Decimal('0.00001')))
    except Exception:
        return s


def compare(expected: dict, got: dict) -> dict:
    """{column: (expected, got)} for every column that differs, allocated / time columns left out."""
    out = {}
    for col, val in expected.items():
        if col in W.ALLOCATED_OR_TIME or col == 'docnumber' or isinstance(val, W._Marker):
            continue
        g = got.get(col)
        if _n(val) != _n(g) and not (val in (None, '') and g in (None, '')):
            out[col] = (_n(val), _n(g))
    return out


def build_plan_like(conn, branch: str, like_doc: int, n_lines: int, usercode: str):
    """A probe plan copying native 125 #like_doc's first lines, qty 1 pack each, from live data."""
    header = S.doc_header(conn, branch, S.DOC_ISSUE, like_doc)
    if not header:
        raise CommandError(f'إذن الصرف {like_doc} غير موجود في فرع {branch}.')
    h = header[0]
    native = sorted(S.doc_lines(conn, branch, S.DOC_ISSUE, like_doc), key=lambda r: int(r['dblitemflag'] or 0))
    store = str(h['storecode']).strip()
    lines = []
    for nl in native:
        code = str(nl['itemcode']).strip()
        it = S.select_rows(conn, 'SELECT itemsaleprice, itemsalestax, itemcostprice, packqty FROM items '
                                 'WHERE itemcode = ?', [code])
        stk = S.select_rows(conn, 'SELECT nowqty, nowcostprice FROM stkbal WHERE branchcode = ? AND storecode = ? '
                                  'AND itemcode = ?', [branch, store, code])
        lots = S.select_rows(conn, 'SELECT itemexpirydate, itemqty, batchno FROM stkbalexpiry WHERE storecode = ? '
                                   'AND itemcode = ? AND itemqty >= 1 ORDER BY itemexpirydate', [store, code])
        if not it or not stk or not lots or float(stk[0]['nowqty'] or 0) < 1:
            continue                                          # nothing to issue from this item now
        same = [l for l in lots if _n(l['itemexpirydate']) == _n(nl['itemexpirydate'])]
        lot = (same or lots)[0]
        exp = lot['itemexpirydate']
        lines.append(W.Doc125Line(
            itemcode=code, qty=Decimal('1'), unit='pack', packqty=int(it[0]['packqty'] or 1),
            expiry=exp.date() if hasattr(exp, 'date') else date.fromisoformat(str(exp)[:10]),
            stock_before=Decimal(str(stk[0]['nowqty'])), cost=Decimal(str(stk[0]['nowcostprice'])),
            saleprice=Decimal(str(it[0]['itemsaleprice'])), saletax=Decimal(str(it[0]['itemsalestax'] or 0)),
            listcost=Decimal(str(it[0]['itemcostprice'])), batch=str(lot.get('batchno') or '').strip()))
        if len(lines) >= n_lines:
            break
    if not lines:
        raise CommandError('لا يوجد صنف من هذا الإذن له رصيد الآن — اختر إذناً آخر.')
    return W.Doc125Plan(branchcode=branch, storecode=store, to_branchcode=str(h['cust_branch_code']).strip(),
                        to_storecode=str(h['cust_branch_store']).strip(), usercode=usercode, lines=lines)


class Command(BaseCommand):
    help = 'ROLLBACK-ONLY rehearsal of a SOFTECH doc 125 insert (S0) — never commits'

    def add_arguments(self, parser):
        parser.add_argument('--branch', required=True)
        parser.add_argument('--like-doc', type=int, required=True, dest='like_doc',
                            help='a native 125 docnumber at that branch to copy the shape from')
        parser.add_argument('--lines', type=int, default=2)
        parser.add_argument('--confirm', action='store_true',
                            help='required: runs real INSERTs on SOFTECH inside a transaction that is rolled back')
        parser.add_argument('--out', default=None)
        parser.add_argument('--diagnose', action='store_true',
                            help='stage markers: report which statement the trigger refuses (doc 42 §9)')
        parser.add_argument('--counter', choices=W.COUNTER_MODES, default=W.DEFAULT_COUNTER_MODE,
                            help="update lastdocnumberout before / after the inserts, or 'none' (leave it to the trigger)")
        parser.add_argument('--stamp', default=None,
                            help='write-attempt key TR<n> → header vf2; proves the stamp survives the triggers and '
                                 'the in-batch guard sees it (rollback only)')
        parser.add_argument('--table-dumped-now', action='store_true', dest='table_dumped_now',
                            help='header table_dumped = getdate(), as native 125 headers carry')

    def handle(self, *args, **o):
        from core.softech_switches import command_require_probes
        command_require_probes('probe_transfer_125_write')
        stamp = o.get('stamp')
        if stamp is not None and not re.match(r'^TR\d{1,13}$', str(stamp)):
            raise CommandError('--stamp must look like TR<digits> (up to 13 digits).')
        if not o.get('confirm'):
            raise CommandError('--confirm مطلوب: الأمر يُدخل إذن صرف حقيقياً داخل معاملة ثم يتراجع عنها.')
        from apps.transfers.management.commands.probe_transfer_125 import _connect
        branch = str(o['branch'])
        usercode = str(getattr(settings, 'ERP_SERVICE_USERCODE', '') or '1509')
        conn = _connect(branch)
        if o.get('diagnose'):
            try:
                plan = build_plan_like(conn, branch, o['like_doc'], max(1, int(o['lines'])), usercode)
                res = W.probe_variant(conn, plan, counter_mode=o['counter'], table_dumped_now=o['table_dumped_now'])
                left = S.doc_header(conn, branch, S.DOC_ISSUE, int(float(res['status'][0]))) if res['status'] else []
                ctr = S.select_rows(conn, 'SELECT lastdocnumberout FROM lastdocnumbers WHERE branchcode = ?', [branch])
            finally:
                conn.close()
            self.stdout.write(
                f'variant counter={res["counter_mode"]} table_dumped_now={res["table_dumped_now"]}\n'
                f'stages reached: {res["stages"]}\nerror: {res["error"] or "none"}\n'
                f'counter in tran (end): {res["counter_now_in_tran"]} · status {res["status"]}\n'
                f'after rollback: document left {"YES — CHECK NOW" if left else "no"} · counter {ctr}')
            return
        try:
            plan = build_plan_like(conn, branch, o['like_doc'], max(1, int(o['lines'])), usercode)
            if stamp:
                plan.reference = stamp
            res = W._write_tx(conn, plan, commit=False, counter_mode=o['counter'],      # the batch ends in ROLLBACK
                              guard_echo=bool(stamp))
            cap = res['capture']
            expected = W.build_rows(plan, docnumber=res['docnumber'])
            diffs = {'header': compare(expected['stktransm'][0], (cap.get('header') or [{}])[0]),
                     'lines': [compare(e, g) for e, g in zip(expected['stktrans'], cap.get('lines') or [])]}
            after = {
                'document': S.doc_header(conn, branch, S.DOC_ISSUE, res['docnumber']) if res['docnumber'] else [],
                'counter': S.select_rows(conn, 'SELECT lastdocnumberout FROM lastdocnumbers WHERE branchcode = ?',
                                         [branch]),
                'stkbal': [r for l in plan.lines for r in S.select_rows(
                    conn, 'SELECT itemcode, nowqty FROM stkbal WHERE branchcode = ? AND storecode = ? AND itemcode = ?',
                    [branch, plan.storecode, l.itemcode])],
            }
        finally:
            conn.close()
        report = {'branch': branch, 'like_doc': o['like_doc'], 'at': datetime.now().isoformat(timespec='seconds'),
                  'plan': [{'itemcode': l.itemcode, 'expiry': l.expiry, 'stock_before': l.stock_before, 'cost': l.cost}
                           for l in plan.lines],
                  'result': {k: v for k, v in res.items() if k != 'capture'}, 'capture_in_tran': cap,
                  'diffs': diffs, 'after_rollback': after}
        out = Path(o['out'] or Path(settings.MEDIA_ROOT) / 'reports' / 'softech_125')
        out.mkdir(parents=True, exist_ok=True)
        path = out / f'probe_{branch}_{datetime.now():%Y%m%d_%H%M%S}.json'
        path.write_text(json.dumps(S.to_jsonable(report), ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        clean = not after['document']
        self.stdout.write(
            f'docnumber {res["docnumber"]} · header {res["hdr"]} · lines {res["lines"]}/{len(plan.lines)} · '
            f'err {res["err"]} · verified {res["verified"]} · committed {res["committed"]}\n'
            f'column diffs: header {len(diffs["header"])} · lines {[len(d) for d in diffs["lines"]]}\n'
            f'after rollback: document left {"NO (clean)" if clean else "YES — CHECK NOW"} · '
            f'counter {after["counter"]}\nreport → {path}'
            + (f'\nvf2 kept: {(cap.get("header") or [{}])[0].get("vf2")} · guard_again: {res["guard_again"]} '
               f'(expected {stamp} and 1)' if stamp else ''))

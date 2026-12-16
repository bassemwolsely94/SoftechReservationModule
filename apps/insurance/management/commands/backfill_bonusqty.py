"""
Backfill stale `stktrans.bonusqty` on receipts our insurance re-price touched.

bonusqty = the per-strip price SOFTECH PRINTS on the receipt for pack-split items,
natively kept at itemsaleprice / packing (packing = strips per pack, constant per
item).  Our earlier re-price updated itemsaleprice but not bonusqty, so those
receipts print the OLD strip price while their totals are already correct.

This finds every line we re-priced whose bonusqty drifted, computes the correct
value from the item's NATIVE packing (the mode of itemsaleprice/bonusqty across all
of that item's lines — our few broken lines are the outliers), and — with --apply —
writes it on HQ + branch together, recording each node's own before-value on a revertible
SoftechRepriceRun.

Audit 2026-12-16: INS-11 — a receipt whose branch node is offline is SKIPPED (listed), never
written on HQ alone; each node's before-value is read from that node.  INS-3/INS-9 — every
UPDATE carries the full document key (docdate), matches a NULL dblitemflag as 0, and must hit
exactly one row.

    python manage.py backfill_bonusqty            # dry-run: print the list
    python manage.py backfill_bonusqty --apply     # write + audit
    python manage.py backfill_bonusqty --item 128721
"""
from collections import Counter
from decimal import Decimal

from django.core.management.base import BaseCommand


# INS-9 receipt key incl. docdate — literal copy of rg.RECEIPT_WHERE (the SQL guard trusts module literals)
_RECEIPT_WHERE = 'docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? AND docdate=CONVERT(datetime,?)'

class Command(BaseCommand):
    help = 'Fix stale stktrans.bonusqty (per-strip receipt price) on re-priced receipts.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='write changes (default: dry-run)')
        parser.add_argument('--item', default=None, help='limit to one itemcode')

    def handle(self, *args, **opts):
        from apps.insurance.reprice_service import (
            _hq_conn, _open_branch, r2, _d, _DOCCODE, write_enabled, RepriceError,
        )
        from apps.insurance import receipt_guards as rg
        from apps.insurance.models import SoftechRepriceRun, SoftechRepriceEdit

        apply = opts['apply']
        only_item = opts['item']

        # 1) affected item -> set of (doc, branch, doccode) from our APPLIED runs
        receipts_by_item = {}
        for run in SoftechRepriceRun.objects.filter(status='applied'):
            for code in (run.new_prices or {}):
                code = str(code).strip()
                if only_item and code != only_item:
                    continue
                receipts_by_item.setdefault(code, set()).add(
                    (run.docnumber, run.branchcode, run.doccode or _DOCCODE))
        if not receipts_by_item:
            self.stdout.write('لا توجد عمليات re-price مُطبَّقة.')
            return

        hq = _hq_conn(charset='cp1256'); hcur = hq.cursor()

        # 2) native packing per item = MODE of round(itemsaleprice/bonusqty, 3)
        packing = {}
        for item in receipts_by_item:
            hcur.execute('SELECT itemsaleprice,bonusqty FROM SOFTECHDB9.dbo.stktrans '
                         'WHERE itemcode=? AND doccode=? AND bonusqty>0 AND itemsaleprice>0',
                         [item, _DOCCODE])
            ratios = Counter()
            for sp, bq in hcur.fetchall():
                try:
                    ratios[round(float(sp) / float(bq), 3)] += 1
                except ZeroDivisionError:
                    pass
            if ratios:
                packing[item] = Decimal(str(ratios.most_common(1)[0][0]))

        # 3) find stale lines within OUR receipts
        # fixes[(doc,branch,doccode)] = [(item, flag, before, after), ...]
        fixes = {}
        for item, receipts in receipts_by_item.items():
            pk = packing.get(item)
            if not pk or pk == 0:
                continue
            for (doc, branch, doccode) in receipts:
                hcur.execute('SELECT dblitemflag,itemsaleprice,bonusqty FROM SOFTECHDB9.dbo.stktrans '
                             'WHERE docnumber=CONVERT(numeric(6),?) AND branchcode=? AND doccode=? '
                             'AND itemcode=? AND bonusqty>0', [doc, branch, doccode, item])
                for flag, sp, bq in hcur.fetchall():
                    correct = r2(_d(sp) / pk)
                    if abs(float(correct) - float(bq)) >= 0.01:
                        fixes.setdefault((doc, branch, doccode), []).append(
                            (item, int(_d(flag)), float(bq), float(correct)))

        # 4) print the list
        total_lines = sum(len(v) for v in fixes.values())
        self.stdout.write(self.style.WARNING(
            f'\n{"APPLY" if apply else "DRY-RUN"} — {len(fixes)} إيصال · {total_lines} بند · '
            f'{len(packing)} صنف\n'))
        for item in sorted(packing):
            self.stdout.write(f'  صنف {item}: packing (strips/pack) = {packing[item]}')
        self.stdout.write('')
        for (doc, branch, doccode) in sorted(fixes):
            for (item, flag, before, after) in fixes[(doc, branch, doccode)]:
                self.stdout.write(
                    f'  #{doc} فرع {branch} · صنف {item} flag {flag} · '
                    f'bonusqty {before} → {after}')

        if not apply:
            self.stdout.write(self.style.NOTICE('\n(dry-run — أعد التشغيل بـ --apply للكتابة)'))
            hcur.close(); hq.close()
            return

        if not write_enabled():
            self.stdout.write(self.style.ERROR('الكتابة إلى سوفتك معطّلة (INSURANCE_SOFTECH_WRITE_ENABLED=False).'))
            hcur.close(); hq.close()
            return

        # 5) apply per receipt: HQ + branch together (branch offline → skipped); audited + revertible
        reprinted = []
        skipped = []
        line_where = (f'WHERE {_RECEIPT_WHERE} AND itemcode=? AND isnull(dblitemflag,0)=?')

        def one(cur, sql, params):
            cur.execute(sql, params)
            rc = getattr(cur, 'rowcount', None)
            if not isinstance(rc, int) or rc != 1:
                raise RepriceError(f'تعديل bonusqty أصاب {rc} صفاً بدل صف واحد — أُلغى.')

        def node_before(cur, key, item, flag):
            cur.execute(f'SELECT bonusqty FROM SOFTECHDB9.dbo.stktrans {line_where}', key + [item, flag])  # nosec B608 - line_where is the module constant _RECEIPT_WHERE plus literals; values are ? parameters
            rows = cur.fetchall() or []
            if len(rows) != 1:
                raise RepriceError(f'البند {item}/{flag} غير موجود مرة واحدة — أُلغى.')
            return _d(rows[0][0])

        def receipt_date(cur, doc, branch, doccode):
            cur.execute('SELECT docdate FROM SOFTECHDB9.dbo.stktransm WHERE docnumber=CONVERT(numeric(6),?) '
                        'AND branchcode=? AND doccode=?', [doc, branch, doccode])
            rows = cur.fetchall() or []
            if len(rows) != 1:
                raise RepriceError(f'الإيصال #{doc} موجود {len(rows)} مرة — أُلغى.')
            return rg.docdate_param(rows[0][0])

        for (doc, branch, doccode) in sorted(fixes):
            lines = fixes[(doc, branch, doccode)]
            bconn = bcur = None
            try:
                bconn = _open_branch(branch, charset='cp1256')
            except Exception:
                skipped.append((doc, branch))       # INS-11: never HQ alone
                self.stdout.write(self.style.WARNING(f'  ⤼ #{doc} فرع {branch}: الفرع غير متاح — تم التخطى'))
                continue
            run = None
            try:
                bcur = bconn.cursor()
                dd = receipt_date(hcur, doc, branch, doccode)
                if receipt_date(bcur, doc, branch, doccode) != dd:
                    raise RepriceError(f'تاريخ الإيصال #{doc} فى الفرع يختلف عن HQ — أُلغى.')
                key = [doc, branch, doccode, dd]
                befores = {(item, flag): (node_before(hcur, key, item, flag), node_before(bcur, key, item, flag))
                           for (item, flag, _b, _a) in lines}
                run = SoftechRepriceRun.objects.create(
                    docnumber=str(doc), branchcode=str(branch), doccode=doccode,
                    new_prices={'_bonusqty_backfill': ','.join(sorted({l[0] for l in lines}))},
                    net_delta=0, nodes=['HQ', branch], status=SoftechRepriceRun.STATUS_PREVIEW)
                edits = []
                hq.begin(); bconn.begin()
                for (item, flag, _before, after) in lines:
                    rk = {'docnumber': str(doc), 'branchcode': str(branch), 'doccode': doccode,
                          'docdate': dd, 'itemcode': item, 'dblitemflag': flag}
                    for node, cur, before in (('HQ', hcur, befores[(item, flag)][0]),
                                              (branch, bcur, befores[(item, flag)][1])):
                        one(cur, f'UPDATE SOFTECHDB9.dbo.stktrans SET bonusqty=? {line_where}',  # nosec B608 - line_where is the module constant _RECEIPT_WHERE plus literals; values are ? parameters
                            [after] + key + [item, flag])
                        edits.append(SoftechRepriceEdit(
                            run=run, node=node, table='stktrans', row_key=rk,
                            field='bonusqty', before=str(before), after=str(after)))
                bconn.commit()
                hq.commit()
                SoftechRepriceEdit.objects.bulk_create(edits, batch_size=500)
                run.status = SoftechRepriceRun.STATUS_APPLIED
                run.save(update_fields=['status'])
                reprinted.append((doc, branch))
            except Exception as e:
                try: hq.rollback()
                except Exception: pass
                if bconn:
                    try: bconn.rollback()
                    except Exception: pass
                if run is not None:
                    run.status = SoftechRepriceRun.STATUS_FAILED
                    run.error = str(e)[:2000]
                    run.save(update_fields=['status', 'error'])
                self.stdout.write(self.style.ERROR(f'  ✗ #{doc} فرع {branch}: {e}'))
            finally:
                for x in (bcur, bconn):
                    if x is not None:
                        try: x.close()
                        except Exception: pass

        hcur.close(); hq.close()
        self.stdout.write(self.style.SUCCESS(
            f'\n✓ تم إصلاح {len(reprinted)} إيصال. أعد طباعتها من سوفتك:'))
        for (doc, branch) in reprinted:
            self.stdout.write(f'  #{doc} (فرع {branch})')
        if skipped:
            self.stdout.write(self.style.WARNING(
                f'\nتم تخطى {len(skipped)} إيصال (الفرع غير متاح) — أعد التشغيل عندما يتاح الفرع.'))

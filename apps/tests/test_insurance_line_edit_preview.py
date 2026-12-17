"""preview_line_plan: READ-ONLY preview + structural guards + payload (no SOFTECH, no writes)."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.insurance import models as m
from apps.insurance import line_edit_service as les
from apps.insurance.reprice import recompute_line, r2, _d
from apps.insurance.reprice_service import RepriceError


def _line(code, qty, price, flag=1, cd='17', vat='0'):
    rc = recompute_line(new_price=price, transqty=qty, custdiscp=cd, vat_rate=vat)
    ln = {'itemcode': code, 'newcostprice': Decimal('5'), 'bonusqty': Decimal('0'),
          'dblitemflag': flag}
    ln.update(rc)
    return ln


def _header(lines):
    return {'docvalue': sum(l['transprice_total'] for l in lines),
            'docvalue1': sum(l['itemsaleprice'] * l['transqty'] for l in lines),
            'docvalue2': Decimal('9'),
            'docvalue3': sum(l['itemsalestax'] * l['transqty'] for l in lines),
            'cust_branch_code': 'C1', 'trans_time': None}


MASTER = {
    'B': {'name': 'Item B', 'packing': Decimal('1'), 'vat_rate': Decimal('0'), 'cost': Decimal('7')},
}


class _FakeCursor:
    def close(self):
        pass


class _FakeConn:
    def cursor(self):
        return _FakeCursor()

    def close(self):
        pass


def _fake_item_master(cur, code):
    if code in MASTER:
        return dict(MASTER[code])
    raise RepriceError(f'الصنف {code} غير موجود فى سوفتك.')


def _claim():
    c = m.InsuranceClient.objects.create(name='جهة أ')
    sub = m.InsuranceSubClient.objects.create(client=c, name='العاملين')
    return m.InsuranceClaim.objects.create(claim_number='MT-LP-1', subclient=sub,
                                           period_from=date(2026, 10, 1), period_to=date(2026, 10, 31))


class LinePreviewTests(TestCase):
    DOCNO, BRANCH = '925046', '160'

    def setUp(self):
        self.claim = _claim()
        self.two_lines = [_line('A', 2, '100'), _line('X', 1, '50')]
        self.one_line = [_line('A', 2, '100')]
        self._patches = [
            mock.patch.object(les, '_hq_conn', return_value=_FakeConn()),
            mock.patch.object(les, 'read_item_master', side_effect=_fake_item_master),
            # receipt state (paid / returned / e-invoice / payment rows) — test_insurance_audit_t1
            mock.patch.object(les, 'preview_state_issues', return_value=[]),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    def _preview(self, lines, ops):
        header = _header(lines)
        with mock.patch.object(les, '_read_receipt', return_value=(lines, header)):
            return les.preview_line_plan(self.claim, self.DOCNO, self.BRANCH, ops)

    def _codes(self, plan):
        return {i['code'] for i in plan.preview['issues']}

    def test_guard_refuses_omit(self):
        # audit INS-1: undoing an omit needs an INSERT, which SOFTECH posts as a sale
        plan = self._preview(self.two_lines, [{'op': 'omit', 'itemcode': 'A', 'dblitemflag': 1}])
        self.assertTrue(plan.blocked)
        self.assertEqual({'op_posts_stock'}, self._codes(plan))

    def test_guard_refuses_add(self):
        # audit INS-1: an added line is an INSERT, which SOFTECH posts as a sale
        plan = self._preview(self.two_lines, [{'op': 'add', 'itemcode': 'A', 'qty': '1', 'price': '100'}])
        self.assertTrue(plan.blocked)
        self.assertIn('op_posts_stock', self._codes(plan))

    def test_guard_blocks_zero_qty(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '0', 'price': '100'}]
        plan = self._preview(self.two_lines, ops)
        self.assertTrue(plan.blocked)
        self.assertIn('qty_not_positive', self._codes(plan))

    def test_guard_blocks_unknown_item(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'ZZZ', 'qty': '2', 'price': '10'}]
        plan = self._preview(self.two_lines, ops)
        self.assertTrue(plan.blocked)
        self.assertIn('unknown_item', self._codes(plan))

    def test_preview_sets_net_delta_and_issues(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '2', 'price': '105'}]
        header = _header(self.two_lines)
        expected = les.compute_line_edit(self.two_lines, header, ops, {})[3]
        plan = self._preview(self.two_lines, ops)
        self.assertEqual(plan.source, 'lineedit')
        self.assertEqual(plan.net_delta, r2(expected))
        self.assertFalse(plan.blocked)
        self.assertTrue(plan.needs_reason)          # no claim/catalog reference -> off_reference warn
        self.assertEqual(plan.plan, [{'docno': self.DOCNO, 'branch': self.BRANCH, 'ops': ops}])
        self.assertEqual(len(plan.preview['diff']), 1)
        self.assertEqual(plan.preview['current_docvalue'], str(r2(_d(header['docvalue']))))
        self.assertEqual(m.SoftechWritePlan.objects.filter(source='lineedit').count(), 1)

    def test_payload_mirrors_date_payload(self):
        ops = [{'op': 'omit', 'itemcode': 'X', 'dblitemflag': 1}]
        plan = self._preview(self.two_lines, ops)
        body = les.line_plan_payload(plan)
        for key in ('id', 'status', 'blocked', 'needs_reason', 'reason_min_chars',
                    'expires_in', 'write_enabled', 'diff', 'docno', 'branch', 'ops'):
            self.assertIn(key, body)
        self.assertEqual(body['docno'], self.DOCNO)
        self.assertLessEqual(body['expires_in'], 600)

    def test_guard_blocks_duplicate_target(self):
        ops = [{'op': 'add', 'itemcode': 'B', 'qty': '1', 'price': '100'},
               {'op': 'add', 'itemcode': 'B', 'qty': '1', 'price': '100000'}]
        plan = self._preview(self.two_lines, ops)
        self.assertTrue(plan.blocked)
        self.assertIn('duplicate_target', self._codes(plan))

    def test_guard_blocks_price_not_positive(self):
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '2', 'price': '0'}]
        plan = self._preview(self.two_lines, ops)
        self.assertTrue(plan.blocked)
        self.assertIn('price_not_positive', self._codes(plan))

    def test_guard_blocks_ambiguous_replace(self):
        lines = [_line('A', 2, '100', flag=1), _line('A', 1, '100', flag=1), _line('X', 1, '50')]
        plan = self._preview(lines, [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '1', 'price': '100'}])
        self.assertTrue(plan.blocked)
        self.assertIn('ambiguous_line', self._codes(plan))

    def test_guard_blocks_replace_not_on_receipt(self):
        plan = self._preview(self.two_lines, [{'op': 'replace', 'from': 'Z', 'dblitemflag': 1,
                                               'to': 'Z', 'qty': '1', 'price': '10'}])
        self.assertTrue(plan.blocked)
        self.assertIn('not_on_receipt', self._codes(plan))

    def test_guard_blocks_when_receipt_has_open_line_edit(self):
        m.SoftechLineEditRun.objects.create(
            claim=self.claim, docnumber=self.DOCNO, branchcode=self.BRANCH, doccode='115',
            ops=[], before_image={}, status=m.SoftechLineEditRun.STATUS_APPLIED)
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '2', 'price': '105'}]
        plan = self._preview(self.two_lines, ops)
        self.assertTrue(plan.blocked)
        self.assertIn('line_open', self._codes(plan))

    def test_warns_when_receipt_has_applied_reprice_or_date_run(self):
        from datetime import date as _date
        ops = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '2', 'price': '105'}]
        clean = self._preview(self.two_lines, ops)
        self.assertNotIn('older_edit_open', self._codes(clean))
        rp = m.SoftechRepriceRun.objects.create(
            claim=self.claim, docnumber=self.DOCNO, branchcode=self.BRANCH, status='applied')
        dt = m.SoftechDateEditRun.objects.create(
            claim=self.claim, docnumber=self.DOCNO, branchcode=self.BRANCH,
            old_date=_date(2026, 10, 2), new_date=_date(2026, 10, 1))
        plan = self._preview(self.two_lines, ops)
        warn = [i for i in plan.preview['issues'] if i['code'] == 'older_edit_open']
        self.assertEqual(len(warn), 1)
        self.assertEqual(warn[0]['level'], 'warn')
        self.assertIn(f'#{rp.pk}', warn[0]['message'])
        self.assertIn(f'#{dt.pk}', warn[0]['message'])
        self.assertTrue(plan.needs_reason)

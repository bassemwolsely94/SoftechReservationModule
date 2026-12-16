"""apply_line_plan: GATED SOFTECH line-edit writer.

Every SOFTECH connection here is an in-memory fake that RECORDS each statement — nothing can
reach a real SOFTECH node.
"""
import re
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.insurance import models as m
from apps.insurance import line_edit_service as les
from apps.insurance.reprice import recompute_line
from apps.insurance.reprice_service import RepriceError

ON = dict(INSURANCE_SOFTECH_LINE_EDIT_ENABLED=True, WRITER_INSTANCE=True)
DOCNO, BRANCH = '925046', '160'

FULL_COLS = ['docnumber', 'branchcode', 'doccode', 'docdate', 'itemcode', 'transqty',
             'itemsaleprice', 'itemsaleprice_tax', 'itemsalestax', 'transprice',
             'transprice_total', 'additionaldiscp', 'custdiscp', 'newcostprice', 'bonusqty',
             'dblitemflag', 'storecode']


def _row(code, qty, price, flag=1):
    rc = recompute_line(new_price=price, transqty=qty, custdiscp='17', vat_rate='0')
    r = {'docnumber': Decimal(DOCNO), 'branchcode': BRANCH, 'doccode': '115',
         'docdate': datetime(2026, 10, 2), 'itemcode': code, 'newcostprice': Decimal('5'),
         'bonusqty': Decimal('0'), 'dblitemflag': flag, 'storecode': '1'}
    r.update({k: rc[k] for k in ('itemsaleprice', 'itemsaleprice_tax', 'itemsalestax',
                                 'transprice', 'transprice_total', 'additionaldiscp', 'custdiscp',
                                 'transqty')})
    return r


class FakeNode:
    """One SOFTECH node: receipt lines + header + branchesales (+ motalba on HQ)."""

    def __init__(self, name, lines, personnewbal):
        self.name, self.lines = name, lines
        self.header = {'docvalue': sum(l['transprice_total'] for l in lines),
                       'docvalue1': sum(l['itemsaleprice'] * l['transqty'] for l in lines),
                       'docvalue2': Decimal('9'),
                       'docvalue3': sum(l['itemsalestax'] * l['transqty'] for l in lines),
                       'cust_branch_code': 'C1', 'trans_time': datetime(2026, 10, 2, 10, 0),
                       'personnewbal': personnewbal, 'docdate': datetime(2026, 10, 2),
                       'docvaluepay': Decimal('0')}
        self.branchesales = [{'paymentsno': 501, 'paymenttype': '10',
                              'paymentvalue': self.header['docvalue']}]
        self.persondebit = Decimal('5000')     # personsdata (HQ) of the contract client C1
        self.state = {}                        # receipt state overrides (receipt_guards)
        self.motalba = ([{'motalbano': '77', 'docvaluerequired': self.header['docvalue'],
                          'docvalue_grandtotal': self.header['docvalue1']}] if name == 'HQ' else [])
        self.statements, self.committed, self.rolled_back = [], False, False
        self.fail_on = None          # regex: execute raises when it matches
        self.probe = None            # callable run just before a fail_on raise
        self.write_rowcount = 1      # what the driver reports for UPDATE/DELETE/INSERT

    def writes(self):
        return [(s, p) for s, p in self.statements
                if re.match(r'\s*(UPDATE|DELETE|INSERT)', s, re.I)]


CLASSIF = {'A': (None, '1'), 'X': ('1', '1'), 'B': ('1', '1')}   # (importedorigin, storeclassif)


class FakeCursor:
    def __init__(self, node):
        self.node, self.description, self._rows, self.rowcount = node, None, [], -1

    def execute(self, sql, params=None):
        self.node.statements.append((sql, list(params or [])))
        if self.node.fail_on and re.search(self.node.fail_on, sql):
            if self.node.probe:
                self.node.probe()
            raise RuntimeError('fake SOFTECH failure')
        s = ' '.join(sql.split())
        self.description, self._rows, self.rowcount = None, [], 1
        if not s.upper().startswith('SELECT'):
            self.rowcount = self.node.write_rowcount
            return
        cols = [c.strip() for c in s[7:s.upper().index(' FROM ')].split(',')]
        st = self.node.state
        if s.upper().startswith('SELECT COUNT(*)'):
            if 'retqty' in s:
                self._rows = [(st.get('returned_lines', 0),)]
            elif 'r_docnumber' in s:
                self._rows = [(st.get('return_links', 0),)]
            elif 'chequestrans' in s:
                self._rows = [(st.get('cheque_links', 0),)]
            else:
                self._rows = [(len(self.node.lines),)]
        elif 'einv_transm' in s:
            self._rows = list(st.get('einv', []))
        elif 'pos_negsales' in s:
            self._rows = [(f,) for f in st.get('negsales_flags', ())]
        elif 'personsdata' in s:
            self._rows = [(self.node.persondebit,)]
        elif 'itemsorigin' in s:
            code = params[0]
            self._rows = [CLASSIF.get(code, (None, None))]
        elif 'dbo.stktrans ' in s + ' ' and 'stktransm' not in s:
            cols = FULL_COLS if cols == ['*'] else cols
            self._rows = [tuple(l.get(c) for c in cols) for l in self.node.lines]
        elif 'stktransm' in s:
            self._rows = [tuple(st.get(c, self.node.header.get(c)) for c in cols)]
        elif 'branchesales' in s:
            self._rows = [tuple(r[c] for c in cols) for r in self.node.branchesales]
        elif 'motalba' in s:
            self._rows = [tuple(r[c] for c in cols) for r in self.node.motalba]
        self.description = [(c,) for c in cols]

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def close(self):
        pass


class FakeConn:
    def __init__(self, node):
        self.node = node

    def cursor(self):
        return FakeCursor(self.node)

    def begin(self):
        pass

    def commit(self):
        self.node.committed = True

    def rollback(self):
        self.node.rolled_back = True

    def close(self):
        pass


MASTER = {'B': {'name': 'Item B', 'packing': Decimal('1'), 'vat_rate': Decimal('0'), 'cost': Decimal('7')}}


def _fake_master(cur, code):
    if code in MASTER:
        return dict(MASTER[code])
    raise RepriceError('unknown')


class LineApplyTests(TestCase):
    def setUp(self):
        c = m.InsuranceClient.objects.create(name='جهة أ')
        sub = m.InsuranceSubClient.objects.create(client=c, name='العاملين')
        self.claim = m.InsuranceClaim.objects.create(
            claim_number='MT-LA-1', subclient=sub, period_from=date(2026, 10, 1),
            period_to=date(2026, 10, 31), applied_local_disc_pct=Decimal('10'),
            applied_imported_disc_pct=Decimal('20'), applied_tarsia_disc_pct=Decimal('0'))
        # A: local 2×100 = 200 ; X: imported 1×50 = 50
        self.rx = m.InsuranceClaimPrescription.objects.create(
            claim=self.claim, softech_docnumber=DOCNO, softech_branchcode=BRANCH,
            softech_doccode='115', softech_docdate=date(2026, 10, 2), sequence=1,
            local_before=Decimal('200'), imported_before=Decimal('50'),
            gross_before=Decimal('250'), total_discount=Decimal('30'),
            local_discount=Decimal('20'), imported_discount=Decimal('10'), net_after=Decimal('220'))
        self.user = get_user_model().objects.create_user(username='le_apply', password='x')
        self.hq = FakeNode('HQ', [_row('A', 2, '100'), _row('X', 1, '50')], Decimal('1000'))
        self.br = FakeNode(BRANCH, [_row('A', 2, '100'), _row('X', 1, '50')], Decimal('0'))
        self._patches = [
            mock.patch.object(les, '_hq_conn', side_effect=lambda **k: FakeConn(self.hq)),
            mock.patch.object(les, '_open_branch', side_effect=lambda *a, **k: FakeConn(self.br)),
            mock.patch.object(les, 'read_item_master', side_effect=_fake_master),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    def _plan(self, ops, **kw):
        preview = {'docno': DOCNO, 'branch': BRANCH, 'doccode': '115', 'issues': [],
                   'current_docvalue': str(self.hq.header['docvalue'].quantize(Decimal('0.01'))),
                   'user_id': self.user.pk, 'net_delta': '0'}
        preview.update(kw.pop('preview', {}))
        net = les.compute_line_edit(self.hq.lines, self.hq.header, ops, MASTER)[3]
        kw.setdefault('net_delta', net)
        preview['net_delta'] = str(net)
        return m.SoftechWritePlan.objects.create(
            claim=self.claim, source='lineedit', plan=[{'docno': DOCNO, 'branch': BRANCH, 'ops': ops}],
            preview=preview, blocked=False, needs_reason=False, receipt_count=1, **kw)

    REPLACE = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '1', 'price': '60'}]

    def _apply(self, plan, confirm=DOCNO, reason=''):
        return les.apply_line_plan(plan, user=self.user, confirm_text=confirm, reason=reason)

    @override_settings(**ON)
    def test_apply_writes_and_creates_run(self):
        res = self._apply(self._plan(self.REPLACE), confirm='#' + DOCNO)
        run = m.SoftechLineEditRun.objects.get(pk=res['run_id'])
        self.assertEqual(run.status, 'applied')
        self.assertTrue(run.overlay_active)
        self.assertEqual(run.nodes, ['HQ', BRANCH])
        self.assertEqual(run.applied_by, None)
        img = run.before_image
        self.assertEqual(len(img['nodes']['HQ']['lines']['rows']), 2)
        self.assertEqual(len(img['nodes'][BRANCH]['lines']['rows']), 2)
        self.assertEqual(img['nodes']['HQ']['lines']['cols'], FULL_COLS)
        self.assertIn('personnewbal', img['nodes']['HQ']['header'])
        self.assertEqual(len(img['motalba']), 1)
        self.assertEqual(Decimal(res['net_delta']), run.net_delta)
        self.assertTrue(self.hq.committed and self.br.committed)
        # replaced line updated by its OLD key, on both nodes
        for node in (self.hq, self.br):
            ups = [(s, p) for s, p in node.writes() if 'UPDATE SOFTECHDB9.dbo.stktrans ' in s]
            self.assertEqual(len(ups), 1)
            self.assertEqual(ups[0][1][-2:], ['X', 1])
            self.assertIn('B', ups[0][1])
        # personnewbal is never written on any node (owner 2026-12-02); stored unchanged for drift check
        self.assertFalse([s for s, p in self.hq.writes() if 'personnewbal' in s])
        self.assertFalse([s for s, p in self.br.writes() if 'personnewbal' in s])
        self.assertEqual(Decimal(img['personnewbal_new']), Decimal('1000'))
        self.assertTrue([s for s, p in self.hq.writes() if 'motalba' in s])
        self.assertFalse([s for s, p in self.br.writes() if 'motalba' in s])
        plan = m.SoftechWritePlan.objects.get(source='lineedit')
        self.assertEqual(plan.status, m.SoftechWritePlan.STATUS_APPLIED)

    @override_settings(**ON)
    def test_apply_refuses_omit_and_add(self):
        # audit INS-1: add (INSERT) and undo-omit (INSERT) would post stock through tr_stktrans
        ops = [{'op': 'omit', 'itemcode': 'A', 'dblitemflag': 1},
               {'op': 'add', 'itemcode': 'B', 'qty': '2', 'price': '30'}]
        with self.assertRaises(RepriceError):
            self._apply(self._plan(ops))
        self.assertFalse(self.hq.writes() or self.br.writes())
        self.assertFalse(m.SoftechLineEditRun.objects.filter(status='applied').exists())

    def test_line_writer_refuses_insert_or_delete(self):
        # defence in depth below the guard: the node writer itself never INSERTs or DELETEs
        for kw in ({'inserts': [{'itemcode': 'B'}], 'deletes': []},
                   {'inserts': [], 'deletes': [('A', 1)]}):
            with self.assertRaises(RepriceError):
                les._write_line_node(mock.Mock(), DOCNO, BRANCH, '115', ['itemcode', 'dblitemflag'],
                                     kw['deletes'], [], kw['inserts'], ('A', 1), {})

    @override_settings(**ON)
    def test_null_flag_line_matches_op_flag_zero(self):
        # SOFTECH stored NULL; the lines reader shows 0, so the op says 0 - preview + write must match
        for node in (self.hq, self.br):
            node.lines[1]['dblitemflag'] = None
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 0, 'to': 'B', 'qty': '1', 'price': '60'}]
        self.assertFalse([i for i in les._structural_issues(self.hq.lines, ops, set())
                          if i.get('level') == 'block'])
        self._apply(self._plan(ops))
        for node in (self.hq, self.br):
            ups = [(s, p) for s, p in node.writes() if 'UPDATE SOFTECHDB9.dbo.stktrans ' in s]
            self.assertEqual(len(ups), 1)
            self.assertIn('isnull(dblitemflag,0)=?', ups[0][0])
            self.assertEqual(ups[0][1][-2:], ['X', 0])

    @override_settings(**ON)
    def test_apply_refuses_open_run(self):
        m.SoftechLineEditRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH)
        with self.assertRaises(RepriceError):
            self._apply(self._plan(self.REPLACE))
        self.assertFalse(self.hq.writes())

    @override_settings(**ON)
    def test_apply_refuses_stale_preview(self):
        with self.assertRaises(RepriceError):
            self._apply(self._plan(self.REPLACE, preview={'current_docvalue': '1.00'}))
        self.assertFalse(self.hq.writes())
        self.assertFalse(m.SoftechLineEditRun.objects.exists())

    @override_settings(**ON)
    def test_apply_requires_typed_receipt_number(self):
        plan = self._plan(self.REPLACE)
        with self.assertRaises(RepriceError):
            self._apply(plan, confirm='123')
        plan.refresh_from_db()
        self.assertEqual(plan.status, m.SoftechWritePlan.STATUS_PREVIEWED)
        self.assertFalse(self.hq.statements)

    @override_settings(INSURANCE_SOFTECH_LINE_EDIT_ENABLED=False, WRITER_INSTANCE=True)
    def test_apply_blocked_when_writer_off(self):
        with self.assertRaises(RepriceError):
            self._apply(self._plan(self.REPLACE))
        self.assertFalse(self.hq.statements)

    @override_settings(INSURANCE_SOFTECH_WRITE_ENABLED=True, INSURANCE_SOFTECH_LINE_EDIT_ENABLED=False,
                       WRITER_INSTANCE=True)
    def test_reprice_flag_does_not_enable_line_edit(self):
        with self.assertRaises(RepriceError):
            self._apply(self._plan(self.REPLACE))

    @override_settings(**ON)
    def test_apply_flip_prevents_double_apply(self):
        plan = self._plan(self.REPLACE)
        self._apply(plan)
        stale = m.SoftechWritePlan.objects.get(pk=plan.pk)
        stale.status = m.SoftechWritePlan.STATUS_PREVIEWED       # an in-memory stale copy
        with self.assertRaises(RepriceError):
            self._apply(stale)
        self.assertEqual(m.SoftechLineEditRun.objects.count(), 1)

    @override_settings(**ON)
    def test_apply_rolls_back_on_branch_failure(self):
        self.br.fail_on = r'^UPDATE SOFTECHDB9\.dbo\.stktransm'
        with self.assertRaises(RuntimeError):
            self._apply(self._plan(self.REPLACE))
        self.assertTrue(self.hq.rolled_back and self.br.rolled_back)
        self.assertFalse(self.hq.committed or self.br.committed)
        run = m.SoftechLineEditRun.objects.get()
        self.assertEqual(run.status, 'failed')
        self.assertFalse(run.overlay_active)
        self.assertIn('fake SOFTECH failure', run.error)

    @override_settings(**ON)
    def test_apply_never_touches_stkbal(self):
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '2', 'price': '30'},
               {'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '3', 'price': '100'}]
        self._apply(self._plan(ops))
        for node in (self.hq, self.br):
            self.assertTrue(node.statements)
            self.assertFalse([s for s, p in node.statements if re.search(r'stkbal', s, re.I)])
            for s, p in node.writes():
                self.assertRegex(s, r'dbo\.(stktrans|stktransm|branchesales|motalba)\b')

    @override_settings(**ON)
    def test_apply_stores_overlay_rx_values(self):
        res = self._apply(self._plan(self.REPLACE))
        run = m.SoftechLineEditRun.objects.get(pk=res['run_id'])
        ov = run.overlay_rx_values[f'{DOCNO}|{BRANCH}']
        # X (imported, 50) → B (imported, 60): imported 50 → 60
        self.assertEqual(Decimal(ov['local_before']), Decimal('200'))
        self.assertEqual(Decimal(ov['imported_before']), Decimal('60'))
        self.assertEqual(Decimal(ov['tarsia_before']), Decimal('0'))
        self.assertEqual(Decimal(ov['net']), Decimal('228.00'))          # 200·0.9 + 60·0.8
        self.claim.refresh_from_db()
        self.assertEqual(self.claim.final_imported_before, Decimal('60'))
        self.assertEqual(self.claim.final_net_after, Decimal('228.00'))
        self.rx.refresh_from_db()
        self.assertEqual(self.rx.imported_before, Decimal('50'))           # stored row untouched

    # ── review fixes ──────────────────────────────────────────────────────────

    @override_settings(**ON)
    def test_run_not_applied_while_writing_or_on_failure(self):
        seen = []
        self.br.probe = lambda: seen.append(m.SoftechLineEditRun.objects.get().status)
        self.br.fail_on = r'^UPDATE SOFTECHDB9\.dbo\.stktransm'
        with self.assertRaises(RuntimeError):
            self._apply(self._plan(self.REPLACE))
        self.assertEqual(seen, ['applying'])                     # not applied before commit
        self.assertEqual(m.SoftechLineEditRun.objects.get().status, 'failed')

    @override_settings(**ON)
    def test_before_image_build_failure_closes_and_records_failed(self):
        closed = []
        orig = FakeConn.close
        with mock.patch.object(FakeConn, 'close', lambda c: (closed.append(c.node.name), orig(c))),                 mock.patch.object(les, '_line_params', side_effect=ValueError('boom')):
            with self.assertRaises(ValueError):
                self._apply(self._plan(self.REPLACE))
        self.assertIn('HQ', closed)
        self.assertIn(BRANCH, closed)
        run = m.SoftechLineEditRun.objects.get()
        self.assertEqual(run.status, 'failed')
        self.assertFalse(run.overlay_active)
        self.assertIn('boom', run.error)
        self.assertFalse(self.hq.writes() or self.br.writes())

    @override_settings(**ON)
    def test_plan_not_marked_applied_on_refusal(self):
        plan = self._plan(self.REPLACE, preview={'current_docvalue': '1.00'})
        with self.assertRaises(RepriceError):
            self._apply(plan)
        plan.refresh_from_db()
        self.assertEqual(plan.status, m.SoftechWritePlan.STATUS_FAILED)
        self.assertIsNone(plan.applied_at)
        self.assertIn('apply_error', plan.preview)
        with self.assertRaises(RepriceError):                    # consumed: fresh preview needed
            self._apply(plan)

    @override_settings(**ON)
    def test_unknown_rowcount_fails_and_rolls_back(self):
        self.hq.write_rowcount = -1
        with self.assertRaises(RepriceError):
            self._apply(self._plan(self.REPLACE))
        self.assertTrue(self.hq.rolled_back and self.br.rolled_back)
        self.assertFalse(self.hq.committed or self.br.committed)
        self.assertEqual(m.SoftechLineEditRun.objects.get().status, 'failed')

    @override_settings(**ON)
    def test_added_key_collision_on_branch_refused(self):
        # the branch holds a line B/1 that HQ does not: the new B line (flag 1 on HQ) would clash
        self.br.lines.append(_row('B', 1, '1'))
        self.br.header['docvalue'] = self.hq.header['docvalue']
        ops = [{'op': 'add', 'itemcode': 'B', 'qty': '2', 'price': '30'}]
        with self.assertRaises(RepriceError):
            self._apply(self._plan(ops))
        self.assertFalse(self.hq.writes() or self.br.writes())

    @override_settings(**ON)
    def test_post_commit_failure_keeps_run_applied(self):
        with mock.patch('apps.insurance.importer.recalculate_claim_final_totals',
                        side_effect=RuntimeError('totals boom')):
            res = self._apply(self._plan(self.REPLACE))
        self.assertIn('totals boom', res['warning'])
        run = m.SoftechLineEditRun.objects.get(pk=res['run_id'])
        self.assertEqual(run.status, 'applied')
        self.assertIn('totals boom', run.error)
        self.assertEqual(m.SoftechWritePlan.objects.get().status, m.SoftechWritePlan.STATUS_APPLIED)

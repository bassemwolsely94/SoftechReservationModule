"""SOFTECH logic audit 2026-12-16, Task 1 — insurance edit completeness.

INS-2 persondebit (own switch) · INS-3 exactly-one-row + isnull(dblitemflag,0) · INS-4 one payment
row by its PK · INS-5 paid / returned refused, docvalue2 re-foot (own switch) · INS-6 3-day back limit
(test_softech_date_guard) · INS-7 date links · INS-8 e-invoice submitted · INS-9 docdate in every key
· INS-10 flag kept, reservation-linked line refused · INS-11 backfill never HQ alone · FRD-16 open
receipts only.

Every SOFTECH connection is an in-memory fake (recording / stateful) — nothing reaches a real node.
"""
import copy
import io
import re
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.insurance import date_service as ds
from apps.insurance import line_edit_service as les
from apps.insurance import models as m
from apps.insurance import receipt_guards as rg
from apps.insurance import reprice_service as rs
from apps.insurance.reprice_service import RepriceError
from apps.tests import test_insurance_line_edit_apply as base
from apps.tests import test_insurance_line_edit_revert as stateful

DOCNO, BRANCH = base.DOCNO, base.BRANCH
REPRICE_ON = dict(INSURANCE_SOFTECH_WRITE_ENABLED=True, WRITER_INSTANCE=True)
LINE_ON = base.ON
PARTY_ON = dict(INSURANCE_PARTY_BALANCE_SYNC_ENABLED=True)
COST_ON = dict(INSURANCE_COST_REFOOT_ENABLED=True)
DD = '20261002 00:00:00:000'          # docdate param of base._row / FakeNode (2026-10-02)
REASON = 'تصحيح السعر للمرجع المعتمد'


def _state(node):
    return stateful._state(node)


# ── pure helpers ─────────────────────────────────────────────────────────────

class ReceiptGuardHelperTests(TestCase):
    def test_docdate_param_exact(self):
        self.assertEqual(rg.docdate_param(datetime(2026, 10, 2, 13, 5, 7, 250000)), '20261002 13:05:07:250')
        self.assertEqual(rg.docdate_param(date(2026, 10, 2)), DD)
        self.assertEqual(rg.docdate_param('20261002'), DD)
        with self.assertRaises(ValueError):
            rg.docdate_param(None)

    def test_einv_submitted_conservative(self):
        self.assertFalse(rg.einv_submitted([]))
        self.assertFalse(rg.einv_submitted([{'submitstatus': '', 'jsonretstatus': '', 'submituuid': None,
                                             'uuid': None}]))
        for row in ({'jsonretstatus': '200'}, {'jsonretstatus': '202'}, {'submitstatus': 'Valid'},
                    {'submituuid': 'abc'}, {'uuid': 'u-1'}):
            self.assertTrue(rg.einv_submitted([row]), row)

    def test_edit_and_date_issues(self):
        clean = {'docvaluepay': 0, 'returned_lines': 0, 'einv': [], 'return_links': 0, 'cheque_links': 0}
        self.assertEqual(rg.edit_issues(clean, '1') + rg.date_issues(clean, '1'), [])
        def codes(iss):
            return {i['code'] for i in iss}
        self.assertEqual(codes(rg.edit_issues(dict(clean, docvaluepay=Decimal('5')), '1')), {'receipt_paid'})
        self.assertEqual(codes(rg.edit_issues(dict(clean, returned_lines=1), '1')), {'receipt_returned'})
        self.assertEqual(codes(rg.edit_issues(dict(clean, einv=[{'jsonretstatus': '200'}]), '1')),
                         {'einv_submitted'})
        self.assertEqual(codes(rg.date_issues(dict(clean, return_links=2), '1')), {'date_linked_return'})
        self.assertEqual(codes(rg.date_issues(dict(clean, cheque_links=1), '1')), {'date_linked_payment'})
        # any einv row blocks a DATE edit (its key carries the date), submitted or not
        self.assertEqual(codes(rg.date_issues(dict(clean, einv=[{'submitstatus': ''}]), '1')),
                         {'date_linked_einv'})
        # I-5: a reservation/delivery (pos_negsales) points at the receipt by osdocdate
        self.assertEqual(codes(rg.date_issues(dict(clean, negsales_flags={1}), '1')), {'date_linked_reservation'})

    def test_tender_plan(self):
        self.assertEqual(rg.tender_plan([], 100, 120, 'HQ', '1'), [])
        self.assertEqual(rg.tender_plan([(7, '10', Decimal('100'))], Decimal('100'), Decimal('120'), 'HQ', '1'),
                         [(7, Decimal('100'), Decimal('120.00'))])
        with self.assertRaises(ValueError):          # co-pay (cash 30 + credit 10): owner decision pending → refuse
            rg.tender_plan([(7, '10', Decimal('80')), (8, '30', Decimal('20'))], 100, 120, 'HQ', '1')
        with self.assertRaises(ValueError):          # single row that is not the receipt's net
            rg.tender_plan([(7, '10', Decimal('80'))], Decimal('100'), Decimal('120'), 'HQ', '1')

    def test_party_balance_applies_mirrors_trigger(self):
        self.assertTrue(rg.party_balance_applies('160', 'C1', hq_branch='100'))
        self.assertFalse(rg.party_balance_applies('100', 'C1', hq_branch='100'))   # HQ's own receipt
        self.assertFalse(rg.party_balance_applies('160', '1500', hq_branch='100'))
        self.assertFalse(rg.party_balance_applies('160', '1510', hq_branch='100'))
        self.assertFalse(rg.party_balance_applies('160', '', hq_branch='100'))

    def test_cost_delta_native_rule(self):
        self.assertEqual(rg.cost_delta({'transqty': 1, 'newcostprice': 5}, {'transqty': 1, 'newcostprice': 7}),
                         Decimal('2.0000'))
        self.assertEqual(rg.cost_delta({'transqty': 2, 'newcostprice': 5}, {'transqty': 2, 'newcostprice': 5}),
                         Decimal('0.0000'))
        with self.assertRaises(ValueError):       # I-4: no native rule for a qty change
            rg.cost_delta({'transqty': 2, 'newcostprice': 5}, {'transqty': 3, 'newcostprice': 5})

    def test_negsales_issues(self):
        st = {'negsales_flags': {2}}
        self.assertEqual(rg.negsales_issues(st, {1}, '1'), [])
        self.assertEqual([i['code'] for i in rg.negsales_issues(st, {2}, '1')], ['line_linked_reservation'])

    def test_state_read_failure_blocks(self):
        cur = mock.Mock()
        cur.execute.side_effect = RuntimeError('no such table password=hunter2')
        st, iss = rg.state_or_block(cur, '1', '160', '115', datetime(2026, 10, 2))
        self.assertIsNone(st)
        self.assertEqual([i['code'] for i in iss], ['state_unreadable'])
        self.assertNotIn('hunter2', iss[0]['message'])

    def test_read_receipt_state_sql_carries_docdate(self):
        node = base.FakeNode('HQ', [base._row('A', 2, '100')], Decimal('0'))
        cur = base.FakeCursor(node)
        st = rg.read_receipt_state(cur, DOCNO, BRANCH, '115', datetime(2026, 10, 2))
        self.assertEqual(st['einv'], [])
        for sql, params in node.statements:
            self.assertIn(DD, params, sql)


# ── INS-9 reader ─────────────────────────────────────────────────────────────

class ReadReceiptKeyTests(TestCase):
    def test_two_headers_with_same_number_refused(self):
        node = base.FakeNode('HQ', [base._row('A', 2, '100')], Decimal('0'))
        cur = base.FakeCursor(node)
        orig = cur.execute

        def ex(sql, params=None):
            orig(sql, params)
            if 'stktransm' in sql:
                cur._rows = cur._rows * 2
        cur.execute = ex
        with self.assertRaises(RepriceError):
            rs._read_receipt(cur, DOCNO, BRANCH, '115')

    def test_lines_read_by_header_docdate(self):
        node = base.FakeNode('HQ', [base._row('A', 2, '100')], Decimal('0'))
        lines, header = rs._read_receipt(base.FakeCursor(node), DOCNO, BRANCH, '115')
        self.assertEqual(len(lines), 1)
        sql, params = node.statements[-1]
        self.assertIn('docdate=CONVERT(datetime,?)', sql)
        self.assertEqual(params[-1], DD)


# ── shared fixture: one receipt on HQ + branch (stateful fakes) ───────────────

_TX_FIELDS = ('lines', 'header', 'branchesales', 'motalba', 'persondebit')


class TxConn(stateful.StatefulConn):
    """Stateful fake with a real transaction: begin() snapshots the node, rollback() restores it,
    commit() keeps the writes and counts the commit."""

    def begin(self):
        self.node._tx = {f: copy.deepcopy(getattr(self.node, f)) for f in _TX_FIELDS}

    def commit(self):
        self.node.committed = True
        self.node.commits = getattr(self.node, 'commits', 0) + 1
        self.node._tx = None

    def rollback(self):
        self.node.rolled_back = True
        snap = getattr(self.node, '_tx', None)
        if snap:
            for f, v in snap.items():
                setattr(self.node, f, v)
        self.node._tx = None


class _Fixture(TestCase):
    def setUp(self):
        c = m.InsuranceClient.objects.create(name='جهة أ')
        sub = m.InsuranceSubClient.objects.create(client=c, name='العاملين')
        self.claim = m.InsuranceClaim.objects.create(
            claim_number='MT-T1-1', subclient=sub, period_from=date(2026, 10, 1),
            period_to=date(2026, 10, 31), applied_local_disc_pct=Decimal('10'),
            applied_imported_disc_pct=Decimal('20'), applied_tarsia_disc_pct=Decimal('0'))
        m.InsuranceClaimPrescription.objects.create(
            claim=self.claim, softech_docnumber=DOCNO, softech_branchcode=BRANCH,
            softech_doccode='115', softech_docdate=date(2026, 10, 2), sequence=1,
            local_before=Decimal('200'), imported_before=Decimal('50'), gross_before=Decimal('250'),
            total_discount=Decimal('30'), local_discount=Decimal('20'), imported_discount=Decimal('10'),
            net_after=Decimal('220'))
        from django.contrib.auth import get_user_model
        self.user = get_user_model().objects.create_user(username='t1_audit', password='x')
        self.hq = base.FakeNode('HQ', [base._row('A', 2, '100'), base._row('X', 1, '50')], Decimal('1000'))
        self.br = base.FakeNode(BRANCH, [base._row('A', 2, '100'), base._row('X', 1, '50')], Decimal('0'))
        def hq_conn(*a, **k):
            return TxConn(self.hq)

        def br_conn(*a, **k):
            return TxConn(self.br)
        patches = [mock.patch.object(rs, '_hq_conn', side_effect=hq_conn),
                   mock.patch.object(rs, '_open_branch', side_effect=br_conn),
                   mock.patch.object(les, '_hq_conn', side_effect=hq_conn),
                   mock.patch.object(les, '_open_branch', side_effect=br_conn),
                   mock.patch.object(les, 'read_item_master', side_effect=base._fake_master),
                   mock.patch.object(rs, 'build_preview', return_value={
                       'branch_consistency': {'reachable': True}, 'cust_branch_code': 'C1', 'net_delta': '0'})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def writes(self, node, pat):
        return [(s, p) for s, p in node.writes() if re.search(pat, s)]


# ── re-price (apply + revert) ────────────────────────────────────────────────

@override_settings(**REPRICE_ON)
class RepriceAuditTests(_Fixture):
    def _apply(self, price='110'):
        return rs.apply_reprice(self.claim, DOCNO, BRANCH, {'A': price}, confirm=True, reason=REASON)

    def test_keys_rowcount_and_single_payment_row(self):
        res = self._apply()
        for node in (self.hq, self.br):
            ln = self.writes(node, r'^UPDATE SOFTECHDB9\.dbo\.stktrans ')
            self.assertEqual(len(ln), 1)                                    # one statement per line
            self.assertIn('isnull(dblitemflag,0)=?', ln[0][0])             # INS-3
            self.assertIn('docdate=CONVERT(datetime,?)', ln[0][0])         # INS-9
            self.assertIn(DD, ln[0][1])
            hdr = self.writes(node, r'^UPDATE SOFTECHDB9\.dbo\.stktransm ')
            self.assertEqual(len(hdr), 1)
            self.assertIn(DD, hdr[0][1])
            pay = self.writes(node, r'branchesales')
            self.assertEqual(len(pay), 1)
            self.assertIn('paymentsno=?', pay[0][0])                        # INS-4: by its PK
            self.assertEqual(node.branchesales[0]['paymentvalue'], node.header['docvalue'])
        run = m.SoftechRepriceRun.objects.get(pk=res['run_id'])
        pe = run.edits.filter(table='branchesales')
        self.assertEqual(sorted(e.node for e in pe), sorted(['HQ', BRANCH]))
        self.assertTrue(all(e.row_key['paymentsno'] == 501 and e.row_key['docdate'] == DD for e in pe))
        # party switch OFF: personsdata never written
        self.assertFalse(self.writes(self.hq, 'personsdata'))

    def test_revert_roundtrip_exact(self):
        before = (_state(self.hq), _state(self.br))
        res = self._apply()
        self.assertNotEqual(_state(self.hq), before[0])
        rs.revert_run(m.SoftechRepriceRun.objects.get(pk=res['run_id']))
        self.assertEqual((_state(self.hq), _state(self.br)), before)
        for node in (self.hq, self.br):
            for s, p in self.writes(node, r'^UPDATE SOFTECHDB9\.dbo\.(stktrans|stktransm|branchesales) '):
                self.assertIn('docdate=CONVERT(datetime,?)', s)

    def test_zero_rows_aborts_and_rolls_back(self):
        with mock.patch.object(stateful.StatefulCursor, '_write', return_value=0):
            with self.assertRaises(RepriceError):
                self._apply()
        self.assertTrue(self.hq.rolled_back and self.br.rolled_back)
        self.assertFalse(self.hq.committed or self.br.committed)
        self.assertEqual(m.SoftechRepriceRun.objects.get().status, m.SoftechRepriceRun.STATUS_FAILED)

    def test_null_flag_line_matched(self):
        for node in (self.hq, self.br):
            node.lines[0]['dblitemflag'] = None
        self._apply()
        for node in (self.hq, self.br):
            self.assertEqual(node.lines[0]['itemsaleprice'], Decimal('110.0'))

    def test_two_payment_rows_refused(self):
        self.hq.branchesales.append({'paymentsno': 502, 'paymenttype': '30', 'paymentvalue': Decimal('5')})
        with self.assertRaisesRegex(RepriceError, 'التحمّل.*سوفتك مباشرة'):
            self._apply()
        self.assertFalse(self.hq.writes() or self.br.writes())

    def test_paid_returned_einv_refused(self):
        for st, word in (({'docvaluepay': Decimal('10')}, 'سداد'), ({'returned_lines': 1}, 'مرتجع'),
                         ({'einv': [('Valid', '200', 'x', 'y')]}, 'الضريبية')):
            self.hq.state = st
            with self.assertRaisesRegex(RepriceError, word):
                self._apply()
            self.assertFalse(self.hq.writes() or self.br.writes())
        self.assertFalse(m.SoftechRepriceRun.objects.exists())

    def test_open_date_edit_refuses_apply_and_revert(self):
        res = self._apply()
        run = m.SoftechRepriceRun.objects.get(pk=res['run_id'])
        m.SoftechDateEditRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH,
                                            doccode='115', old_date=date(2026, 10, 2),
                                            new_date=date(2026, 10, 1), status='applied')
        with self.assertRaisesRegex(RepriceError, 'تعديل التاريخ'):
            rs.revert_run(run)
        with self.assertRaisesRegex(RepriceError, 'تعديل التاريخ'):
            self._apply('120')

    @override_settings(**REPRICE_ON, **PARTY_ON)
    def test_party_balance_moves_and_reverts(self):
        before = self.hq.persondebit
        res = self._apply()
        run = m.SoftechRepriceRun.objects.get(pk=res['run_id'])
        nd = Decimal(run.edits.get(node='HQ', table='stktransm', field='docvalue').after) - \
            Decimal(run.edits.get(node='HQ', table='stktransm', field='docvalue').before)
        self.assertNotEqual(nd, 0)
        self.assertEqual(self.hq.persondebit, before + nd)                 # INS-2, HQ only
        self.assertEqual(self.br.persondebit, Decimal('5000'))
        self.assertFalse(self.writes(self.br, 'personsdata'))
        pe = run.edits.get(table='personsdata')
        self.assertEqual((pe.node, pe.row_key, Decimal(pe.before)), ('HQ', {'personcode': 'C1'}, before))
        rs.revert_run(run)
        self.assertEqual(self.hq.persondebit, before)

    @override_settings(**REPRICE_ON, **PARTY_ON, SOFTECH_HQ_BRANCH_CODE=BRANCH)
    def test_party_not_moved_for_hq_own_receipt(self):
        self._apply()
        self.assertFalse(self.writes(self.hq, 'personsdata'))

    @override_settings(**REPRICE_ON, **PARTY_ON)
    def test_party_revert_status_save_fails_then_retry_exact(self):
        """I-2: the REVERTED status is recorded before SOFTECH commits — a failed save leaves SOFTECH
        unchanged, and the retry subtracts the persondebit Δ exactly once."""
        before = self.hq.persondebit
        run = m.SoftechRepriceRun.objects.get(pk=self._apply()['run_id'])
        orig = m.SoftechRepriceRun.save

        def failing(obj, *a, **k):
            if 'reverted_at' in (k.get('update_fields') or ()):
                raise RuntimeError('db hiccup')
            return orig(obj, *a, **k)
        with mock.patch.object(m.SoftechRepriceRun, 'save', failing):
            with self.assertRaises(RuntimeError):
                rs.revert_run(run)
        self.assertNotEqual(self.hq.persondebit, before)        # SOFTECH rolled back, still applied
        run.refresh_from_db()
        self.assertEqual(run.status, m.SoftechRepriceRun.STATUS_APPLIED)
        rs.revert_run(run)
        self.assertEqual(self.hq.persondebit, before)
        run.refresh_from_db()
        self.assertEqual(run.status, m.SoftechRepriceRun.STATUS_REVERTED)

    @override_settings(**REPRICE_ON, **PARTY_ON)
    def test_party_revert_retry_after_softech_committed_does_not_subtract_twice(self):
        """I-2: SOFTECH already reverted but the run still says APPLIED (status lost after the
        SOFTECH commit) — the retry records the status and writes nothing."""
        before = self.hq.persondebit
        run = m.SoftechRepriceRun.objects.get(pk=self._apply()['run_id'])
        rs.revert_run(run)
        self.assertEqual(self.hq.persondebit, before)
        m.SoftechRepriceRun.objects.filter(pk=run.pk).update(status=m.SoftechRepriceRun.STATUS_APPLIED)
        run.refresh_from_db()
        n_writes = len(self.hq.writes())
        rs.revert_run(run)
        self.assertEqual(self.hq.persondebit, before)           # not subtracted again
        self.assertEqual(len(self.hq.writes()), n_writes)
        run.refresh_from_db()
        self.assertEqual(run.status, m.SoftechRepriceRun.STATUS_REVERTED)

    @override_settings(**REPRICE_ON, **PARTY_ON)
    def test_party_revert_refused_when_receipt_drifted(self):
        run = m.SoftechRepriceRun.objects.get(pk=self._apply()['run_id'])
        self.hq.header['docvalue'] = Decimal('1.23')
        with self.assertRaisesRegex(RepriceError, 'لا يطابق قيمة التطبيق'):
            rs.revert_run(run)

    @override_settings(**REPRICE_ON, **PARTY_ON)
    def test_apply_records_edits_before_softech_commit(self):
        """I-2 / P-15: when the edit rows cannot be recorded, nothing reaches SOFTECH."""
        before = (_state(self.hq), _state(self.br))
        with mock.patch.object(m.SoftechRepriceEdit.objects, 'bulk_create', side_effect=RuntimeError('pg')):
            with self.assertRaises(RuntimeError):
                self._apply()
        self.assertFalse(self.hq.committed or self.br.committed)
        self.assertTrue(self.hq.rolled_back and self.br.rolled_back)
        self.assertEqual(m.SoftechRepriceRun.objects.get().status, m.SoftechRepriceRun.STATUS_FAILED)
        self.assertFalse(m.SoftechRepriceEdit.objects.exists())
        self.assertEqual((_state(self.hq), _state(self.br)), before)

    def test_preview_blocks_state(self):
        self.hq.state = {'docvaluepay': Decimal('3')}
        with mock.patch('apps.insurance.importer._get_connection',
                        side_effect=lambda: stateful.StatefulConn(self.hq)):
            plan = rs.preview_plan(self.claim, [{'docno': DOCNO, 'branch': BRANCH, 'prices': {'A': '110'}}],
                                   user=self.user)
        self.assertTrue(plan.blocked)
        codes = {i['code'] for r in plan.preview['receipts'] for i in r['issues']}
        self.assertIn('receipt_paid', codes)


@override_settings(**REPRICE_ON)
class RepriceLegacyRevertTests(_Fixture):
    def test_legacy_edit_without_docdate_or_paymentsno_still_exactly_one_row(self):
        run = m.SoftechRepriceRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH,
                                                 doccode='115', status='applied', nodes=['HQ', BRANCH])
        rk = {'docnumber': DOCNO, 'branchcode': BRANCH, 'doccode': '115'}
        m.SoftechRepriceEdit.objects.create(run=run, node='HQ', table='branchesales', row_key=rk,
                                            field='paymentvalue', before='1', after='2')
        self.hq.branchesales.append({'paymentsno': 502, 'paymenttype': '30', 'paymentvalue': Decimal('5')})
        with self.assertRaises(RepriceError):          # two rows: the old all-rows write is not exact
            rs.revert_run(run)
        self.assertTrue(self.hq.rolled_back)
        run.refresh_from_db()
        self.assertEqual(run.status, 'applied')

    def test_unexpected_table_refused(self):
        run = m.SoftechRepriceRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH,
                                                 doccode='115', status='applied', nodes=['HQ'])
        m.SoftechRepriceEdit.objects.create(run=run, node='HQ', table='stkbal', row_key={},
                                            field='nowqty', before='1', after='2')
        with self.assertRaises(RepriceError):
            rs.revert_run(run)


# ── line edit (apply + revert) ───────────────────────────────────────────────

class LineEditAuditTests(_Fixture):
    REPLACE = [{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '1', 'price': '60'}]

    def _plan(self, ops=None):
        ops = ops or self.REPLACE
        net = les.compute_line_edit(self.hq.lines, self.hq.header, ops, base.MASTER)[3]
        preview = {'docno': DOCNO, 'branch': BRANCH, 'doccode': '115', 'issues': [],
                   'current_docvalue': str(self.hq.header['docvalue'].quantize(Decimal('0.01'))),
                   'user_id': self.user.pk, 'net_delta': str(net)}
        return m.SoftechWritePlan.objects.create(
            claim=self.claim, source='lineedit', plan=[{'docno': DOCNO, 'branch': BRANCH, 'ops': ops}],
            preview=preview, blocked=False, needs_reason=False, receipt_count=1, net_delta=net)

    def _apply(self, ops=None):
        res = les.apply_line_plan(self._plan(ops), user=self.user, confirm_text=DOCNO)
        return m.SoftechLineEditRun.objects.get(pk=res['run_id'])

    @override_settings(**LINE_ON)
    def test_keys_and_single_payment_row(self):
        run = self._apply()
        self.assertEqual(run.before_image['docdate'], DD)
        for node in (self.hq, self.br):
            for s, p in self.writes(node, r'^UPDATE SOFTECHDB9\.dbo\.(stktrans|stktransm) '):
                self.assertIn('docdate=CONVERT(datetime,?)', s)
                self.assertIn(DD, p)
            pay = self.writes(node, 'branchesales')
            self.assertEqual(len(pay), 1)
            self.assertIn('paymentsno=?', pay[0][0])
            # INS-10: the replaced line kept its own dblitemflag
            self.assertEqual({(l['itemcode'], l['dblitemflag']) for l in node.lines}, {('A', 1), ('B', 1)})
        self.assertFalse(self.writes(self.hq, 'personsdata'))           # party switch OFF
        self.assertFalse(self.writes(self.hq, 'docvalue2'))             # cost switch OFF
        self.assertIsNone(run.before_image['party'])
        self.assertIsNone(run.before_image['docvalue2_new'])

    @override_settings(**LINE_ON, **PARTY_ON, **COST_ON)
    def test_party_and_cost_refoot_roundtrip(self):
        before = (_state(self.hq), _state(self.br))
        run = self._apply()
        nd = run.net_delta
        self.assertEqual(self.hq.persondebit, Decimal('5000') + nd)       # INS-2 (HQ only)
        self.assertEqual(self.br.persondebit, Decimal('5000'))
        # INS-5: X (qty 1, cost 5) → B (qty 1, cost 7): docvalue2 + 2 on both nodes
        self.assertEqual(self.hq.header['docvalue2'], Decimal('11.0'))
        self.assertEqual(self.br.header['docvalue2'], Decimal('11.0'))
        self.assertEqual(run.before_image['party']['personcode'], 'C1')
        les.revert_line_edit(run, target='both', user=self.user)
        self.assertEqual((_state(self.hq), _state(self.br)), before)

    @override_settings(**LINE_ON, **COST_ON)
    def test_qty_change_refused_while_cost_refoot_on(self):
        """I-4: no native docvalue2 rule for a quantity change — refused while the switch is on."""
        with self.assertRaisesRegex(RepriceError, 'INSURANCE_COST_REFOOT_ENABLED'):
            self._apply([{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '2', 'price': '60'}])
        self.assertFalse(self.hq.writes() or self.br.writes())

    @override_settings(**LINE_ON)
    def test_qty_change_allowed_with_cost_refoot_off(self):
        self._apply([{'op': 'replace', 'from': 'X', 'dblitemflag': 1, 'to': 'B', 'qty': '2', 'price': '60'}])
        self.assertFalse(self.writes(self.hq, 'docvalue2'))

    @override_settings(**LINE_ON)
    def test_reservation_linked_line_refused(self):
        self.hq.state = {'negsales_flags': {1}}
        with self.assertRaisesRegex(RepriceError, 'pos_negsales'):
            self._apply()
        self.assertFalse(self.hq.writes() or self.br.writes())

    @override_settings(**LINE_ON)
    def test_paid_receipt_and_two_payment_rows_refused(self):
        self.hq.state = {'docvaluepay': Decimal('1')}
        with self.assertRaises(RepriceError):
            self._apply()
        self.hq.state = {}
        self.br.branchesales.append({'paymentsno': 502, 'paymenttype': '30', 'paymentvalue': Decimal('5')})
        with self.assertRaises(RepriceError):
            self._apply()
        self.assertFalse(self.hq.writes() or self.br.writes())

    @override_settings(**LINE_ON)
    def test_revert_refused_while_date_edit_open(self):
        run = self._apply()
        m.SoftechDateEditRun.objects.create(claim=self.claim, docnumber=DOCNO, branchcode=BRANCH,
                                            doccode='115', old_date=date(2026, 10, 2),
                                            new_date=date(2026, 10, 1), status='applied')
        with self.assertRaisesRegex(RepriceError, 'تعديل التاريخ'):
            les.revert_line_edit(run)

    def test_compute_keeps_flag_and_refuses_clash(self):
        lines = [base._row('A', 2, '100', flag=1), base._row('X', 1, '50', flag=2),
                 base._row('B', 1, '30', flag=2)]
        header = base.FakeNode('HQ', lines, Decimal('0')).header
        ops = [{'op': 'replace', 'from': 'A', 'dblitemflag': 1, 'to': 'B', 'qty': '1', 'price': '60'}]
        new_lines = les.compute_line_edit(lines, header, ops, base.MASTER)[0]
        self.assertEqual([(l['itemcode'], l['dblitemflag']) for l in new_lines], [('B', 1), ('X', 2), ('B', 2)])
        ops = [{'op': 'replace', 'from': 'X', 'dblitemflag': 2, 'to': 'B', 'qty': '1', 'price': '60'}]
        with self.assertRaises(RepriceError):
            les.compute_line_edit(lines, header, ops, base.MASTER)

    def test_code_change_warns_newqty(self):
        issues = les._structural_issues(self.hq.lines, self.REPLACE, set())
        self.assertIn(('warn', 'newqty_stale'), {(i['level'], i['code']) for i in issues})
        same = [{'op': 'replace', 'from': 'A', 'to': 'A', 'qty': '3', 'price': '100'}]
        self.assertNotIn('newqty_stale', {i['code'] for i in les._structural_issues(self.hq.lines, same, set())})


# ── date edit ────────────────────────────────────────────────────────────────

class _DateCur:
    """Recording fake for the date writer: docdate, line count, receipt state, rowcounts."""

    def __init__(self, node):
        self.node, self._rows, self.rowcount = node, [], 1

    def execute(self, sql, params=None):
        s = ' '.join(sql.split())
        self.node['stmts'].append((s, list(params or [])))
        st = self.node.get('state', {})
        if s.startswith('SELECT docdate'):
            self._rows = [(self.node['docdate'],)]
        elif s.startswith('SELECT COUNT(*)'):
            if 'retqty' in s:
                self._rows = [(st.get('returned_lines', 0),)]
            elif 'r_docnumber' in s:
                self._rows = [(st.get('return_links', 0),)]
            elif 'chequestrans' in s:
                self._rows = [(st.get('cheque_links', 0),)]
            else:
                self._rows = [(self.node['lines'],)]
        elif s.startswith('SELECT docvaluepay'):
            self._rows = [(st.get('docvaluepay', 0),)]
        elif 'einv_transm' in s:
            self._rows = st.get('einv', [])
        elif 'pos_negsales' in s:
            self._rows = [(f,) for f in st.get('negsales', ())]
        elif s.startswith('SELECT'):
            self._rows = []
        else:
            if 'dbo.stktrans ' in s:
                self.rowcount = self.node['rc'].get('stktrans', self.node['lines'])
            else:
                self.rowcount = self.node['rc'].get('other', 1)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _DateConn:
    def __init__(self, node):
        self.node = node

    def cursor(self):
        return _DateCur(self.node)

    def begin(self):
        pass

    def commit(self):
        self.node['committed'] = True

    def rollback(self):
        self.node['rolled_back'] = True

    def close(self):
        pass


@override_settings(**REPRICE_ON)
class DateEditAuditTests(TestCase):
    OLD, NEW = date(2026, 10, 30), '2026-10-28'

    def setUp(self):
        c = m.InsuranceClient.objects.create(name='ج')
        sub = m.InsuranceSubClient.objects.create(client=c, name='ف')
        self.claim = m.InsuranceClaim.objects.create(claim_number='MT-T1-D', subclient=sub,
                                                     period_from=date(2026, 10, 1), period_to=date(2026, 10, 31))
        def mk():
            return {'docdate': datetime(2026, 10, 30), 'lines': 2, 'stmts': [], 'rc': {}}
        self.hq, self.br = mk(), mk()
        from django.utils import timezone
        for p in (mock.patch.object(ds, '_hq_conn', side_effect=lambda **k: _DateConn(self.hq)),
                  mock.patch.object(ds, '_open_branch', side_effect=lambda *a, **k: _DateConn(self.br)),
                  mock.patch.object(timezone, 'localdate', return_value=date(2026, 11, 1))):
            p.start()
            self.addCleanup(p.stop)

    def _apply(self):
        return ds.apply_date_edit(self.claim, DOCNO, BRANCH, self.NEW, confirm=True)

    def _writes(self, node):
        return [(s, p) for s, p in node['stmts'] if s.startswith('UPDATE')]

    def test_keys_carry_old_docdate_and_rowcounts(self):
        res = self._apply()
        run = m.SoftechDateEditRun.objects.get(pk=res['run_id'])
        for node in (self.hq, self.br):
            ups = [(s, p) for s, p in self._writes(node) if 'motalba' not in s]
            self.assertEqual(len(ups), 2)
            for s, p in ups:
                self.assertIn('docdate=CONVERT(datetime,?)', s.split(' WHERE ')[1])
                self.assertEqual(p[-1], '20261030 00:00:00:000')
        ds.revert_date_edit(run, target='both')
        ups = [(s, p) for s, p in self._writes(self.hq) if 'motalba' not in s][2:]
        self.assertTrue(ups and all(p[-1] == '20261028 00:00:00:000' and p[0] == '20261030' for s, p in ups))

    def test_line_rowcount_mismatch_aborts(self):
        self.br['rc'] = {'stktrans': 1}          # 2 lines on the receipt, the UPDATE hit 1
        with self.assertRaises(RepriceError):
            self._apply()
        self.assertTrue(self.hq.get('rolled_back') and self.br.get('rolled_back'))
        self.assertEqual(m.SoftechDateEditRun.objects.get().status, 'failed')

    def test_linked_rows_refuse_date_edit(self):
        for st in ({'return_links': 1}, {'cheque_links': 1}, {'einv': [('', '', None, None)]}, {'negsales': [1]},
                   {'docvaluepay': 5}, {'einv': [('Valid', '200', 'u', 'u')]}):
            self.hq['state'] = st
            with self.assertRaises(RepriceError):
                self._apply()
            self.assertFalse(self._writes(self.hq) or self._writes(self.br))
        self.assertFalse(m.SoftechDateEditRun.objects.exists())

    def test_time_part_refused(self):
        self.hq['docdate'] = datetime(2026, 10, 30, 11, 15)
        with self.assertRaisesRegex(RepriceError, 'وقتاً'):
            self._apply()
        self.assertFalse(self._writes(self.hq))

    def test_back_more_than_three_days_refused(self):
        with self.assertRaises(RepriceError):
            ds.apply_date_edit(self.claim, DOCNO, BRANCH, '2026-10-26', confirm=True)
        self.assertFalse(self._writes(self.hq))

    def test_preview_shows_state_blocks(self):
        self.hq['state'] = {'return_links': 2}
        plan = ds.preview_date_plan(self.claim, DOCNO, BRANCH, self.NEW)
        self.assertTrue(plan.blocked)
        self.assertIn('date_linked_return', {i['code'] for i in plan.preview['issues']})


# ── backfill_bonusqty (INS-11) ───────────────────────────────────────────────

class _BfCur:
    def __init__(self, node):
        self.node, self._rows, self.rowcount = node, [], 1

    def execute(self, sql, params=None):
        s = ' '.join(sql.split())
        self.node['stmts'].append((s, list(params or [])))
        if s.startswith('SELECT itemsaleprice,bonusqty'):
            self._rows = [(Decimal('100'), Decimal('10'))] * 3        # packing 10
        elif s.startswith('SELECT dblitemflag,itemsaleprice,bonusqty'):
            self._rows = [(None, Decimal('120'), Decimal('10'))]       # stale: should be 12, NULL flag
        elif s.startswith('SELECT docdate'):
            self._rows = [(datetime(2026, 10, 2),)]
        elif s.startswith('SELECT bonusqty'):
            self._rows = [(self.node['bonus'],)]
        else:
            self._rows = []

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _BfConn(_DateConn):
    def cursor(self):
        return _BfCur(self.node)


@override_settings(**REPRICE_ON)
class BackfillBonusqtyTests(TestCase):
    def setUp(self):
        m.SoftechRepriceRun.objects.create(docnumber=DOCNO, branchcode=BRANCH, doccode='115',
                                           new_prices={'I1': '120'}, status='applied')
        self.hq = {'stmts': [], 'bonus': Decimal('10')}
        self.br = {'stmts': [], 'bonus': Decimal('9.5')}

    def _run(self, branch_ok=True):
        br = (lambda *a, **k: _BfConn(self.br)) if branch_ok else mock.Mock(side_effect=OSError('down'))
        with mock.patch.object(rs, '_hq_conn', side_effect=lambda **k: _BfConn(self.hq)), \
                mock.patch.object(rs, '_open_branch', side_effect=br):
            out = io.StringIO()
            call_command('backfill_bonusqty', '--apply', stdout=out)
        return out.getvalue()

    def _ups(self, node):
        return [(s, p) for s, p in node['stmts'] if s.startswith('UPDATE')]

    def test_branch_offline_skips_receipt(self):
        out = self._run(branch_ok=False)
        self.assertFalse(self._ups(self.hq))                     # never HQ alone
        self.assertIn('تخطى', out)
        self.assertEqual(m.SoftechRepriceRun.objects.count(), 1)

    def test_writes_both_nodes_with_own_before(self):
        self._run()
        for node in (self.hq, self.br):
            ups = self._ups(node)
            self.assertEqual(len(ups), 1)
            self.assertIn('isnull(dblitemflag,0)=?', ups[0][0])
            self.assertIn('docdate=CONVERT(datetime,?)', ups[0][0])
            self.assertEqual(ups[0][1][-1], 0)
        run = m.SoftechRepriceRun.objects.exclude(new_prices__has_key='I1').get()
        befores = {e.node: e.before for e in run.edits.all()}
        self.assertEqual(befores, {'HQ': '10', BRANCH: '9.5'})


# ── FRD-16 ───────────────────────────────────────────────────────────────────

class _MotalbaCur:
    """Fake HQ cursor for the claim reads: one motalba header + its receipt lines (13 cols, [12] status)."""

    def __init__(self, rows):
        self.rows, self._r = rows, []

    def execute(self, sql, params=None):
        flat = ' '.join(sql.split())
        self._r = [('C1', 77, date(2026, 10, 1), date(2026, 10, 31), 1, 100)] if 'GROUP BY' in flat or \
            'motalbano' in flat and 'docvaluerequired' not in flat else list(self.rows)

    def fetchone(self):
        return self._r[0] if self._r else None

    def fetchall(self):
        return list(self._r)

    def close(self):
        pass


class OpenReceiptFlagTests(TestCase):
    """FRD-16 fix round 1: non-open receipts are kept and FLAGGED, never dropped."""

    def test_claim_reads_select_status_and_do_not_filter(self):
        from apps.insurance import sybase_queries as q
        from apps.insurance import sync
        for sql in (q.QUERY_MOTALBA_LINES_BY_NO, q.QUERY_MOTALBA_LINES_BY_PERSONCODE_DATERANGE,
                    q.QUERY_MOTALBA_LINES_TWO_PERSONCODES_DATERANGE, sync.MOTALBA_SELECT):
            flat = ' '.join(sql.split())
            self.assertNotIn("fatcurrentstatus = '15'", flat)
            self.assertIn('AS fatcurrentstatus FROM SOFTECHDB9.dbo.motalba m', flat)
            self.assertIn('s.docdate = m.docdate', flat)       # M-1: native join carries docdate
        # the line layout: [11] docvaluerequired, [12] status, in all three claim reads
        for sql in (q.QUERY_MOTALBA_LINES_BY_NO, q.QUERY_MOTALBA_LINES_BY_PERSONCODE_DATERANGE,
                    q.QUERY_MOTALBA_LINES_TWO_PERSONCODES_DATERANGE):
            cols = ' '.join(sql.split()).split(' FROM SOFTECHDB9.dbo.motalba m')[0]
            self.assertTrue(cols.split('m.docvaluerequired,')[1].strip().startswith('(SELECT MAX(s.fatcurrentstatus)'))

    def test_status_code(self):
        from apps.insurance.sync import status_code
        self.assertEqual([status_code(v) for v in ('15', ' 90 ', None, '')], ['15', '90', '?', '?'])

    def _claim(self, status=''):
        c = m.InsuranceClient.objects.create(name='ج')
        sub = m.InsuranceSubClient.objects.create(client=c, name='ف', softech_personcode='C1') \
            if hasattr(m.InsuranceSubClient, 'softech_personcode') else \
            m.InsuranceSubClient.objects.create(client=c, name='ف')
        claim = m.InsuranceClaim.objects.create(claim_number='MT-T1-F', subclient=sub, softech_motalba_no='77',
                                                imported_personcodes='C1', period_from=date(2026, 10, 1),
                                                period_to=date(2026, 10, 31))
        rx = m.InsuranceClaimPrescription.objects.create(
            claim=claim, softech_docnumber='930593', softech_branchcode='160', softech_doccode='115',
            softech_docdate=date(2026, 10, 3), net_after=Decimal('100'), softech_status=status)
        return claim, rx

    def _lines(self, status):
        return [('C1', 77, '160', 930593, datetime(2026, 10, 3), '115', 1, Decimal('120'), 1, 'P1', '160',
                 Decimal('100'), status)]

    def test_resync_keeps_settled_receipt_and_flags_it(self):
        from apps.insurance import resync
        claim, rx = self._claim('15')
        conn = mock.Mock()
        conn.cursor.side_effect = lambda: _MotalbaCur(self._lines('90'))
        with mock.patch('apps.insurance.importer._get_connection', return_value=conn):
            pv = resync.preview_resync(claim)
        self.assertEqual(pv['removed'], [])                      # never "deleted from SOFTECH"
        self.assertEqual(pv['counts']['not_open'], 1)
        self.assertEqual(pv['not_open'][0]['softech_status'], '90')
        with mock.patch('apps.insurance.importer._get_connection', return_value=conn), \
                mock.patch('apps.insurance.importer.read_discount_rates',
                           return_value=(Decimal('0'), Decimal('0'), Decimal('0'))):
            res = resync.apply_resync(claim, confirm=True)
        rx.refresh_from_db()
        self.assertEqual((res['removed'], res['status_changes'], rx.softech_status), (0, 1, '90'))
        self.assertTrue(rx.softech_not_open)
        self.assertFalse(m.InsuranceClaimExclusion.objects.exists())
        resync.revert_resync(m.ResyncRun.objects.get(pk=res['run_id']))
        rx.refresh_from_db()
        self.assertEqual(rx.softech_status, '15')

    def test_flag_shown_in_readiness_and_serializer(self):
        from apps.insurance.serializers import InsuranceClaimPrescriptionListSerializer
        from apps.insurance.validation import validate_claim_readiness
        claim, rx = self._claim('90')
        checks = {c['key']: c for c in validate_claim_readiness(claim)['checks']}
        self.assertEqual(checks['softech_not_open']['count'], 1)
        self.assertEqual(checks['softech_not_open']['severity'], 'warning')
        rx.softech_status = '15'; rx.save()
        self.assertNotIn('softech_not_open', {c['key'] for c in validate_claim_readiness(claim)['checks']})
        rx.softech_status = ''; rx.save()                        # imported before FRD-16: not flagged
        self.assertFalse(rx.softech_not_open)
        rx.softech_status = '?'; rx.save()
        data = InsuranceClaimPrescriptionListSerializer(rx).data
        self.assertEqual((data['softech_status'], data['softech_not_open']), ('?', True))


# ── switches ─────────────────────────────────────────────────────────────────

class SwitchTests(TestCase):
    def test_new_switches_registered_and_default_off(self):
        from django.conf import settings
        from config.writers import WRITER_FLAGS
        for flag in ('INSURANCE_PARTY_BALANCE_SYNC_ENABLED', 'INSURANCE_COST_REFOOT_ENABLED'):
            self.assertIn(flag, WRITER_FLAGS)
        with override_settings(INSURANCE_PARTY_BALANCE_SYNC_ENABLED=False, INSURANCE_COST_REFOOT_ENABLED=False,
                               WRITER_INSTANCE=True):
            self.assertFalse(rs.party_sync_enabled())
            self.assertFalse(les.cost_refoot_enabled())
        self.assertTrue(hasattr(settings, 'INSURANCE_PARTY_BALANCE_SYNC_ENABLED'))

    def test_receipt_key_literals_match(self):
        """The writers keep a literal copy of the INS-9 key (the static SQL guard trusts module literals)."""
        from apps.insurance.management.commands import backfill_bonusqty as bf
        for k in (les._RECEIPT, rs._RECEIPT_WHERE, ds._RECEIPT_WHERE, bf._RECEIPT_WHERE):
            self.assertEqual(k, rg.RECEIPT_WHERE)
        self.assertTrue(rg.RECEIPT_WHERE.endswith(rg.DOCDATE_WHERE))

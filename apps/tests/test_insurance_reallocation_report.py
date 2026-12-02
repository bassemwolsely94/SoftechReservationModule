"""
Insurance re-allocation & SOFTECH-edit finance report (apps/insurance/reallocation_report.py,
GET /api/insurance/claims/reallocation-report/). Read-only; our DB only — every test runs with the
config.sybase connection factories patched to raise, so any SOFTECH connection would fail the test.
"""
import io
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

import openpyxl
from django.utils import timezone

from apps.insurance import models as m
from apps.insurance.reallocation_report import collect_reallocations
from apps.tests.factories import make_user
from apps.tests.perf.budget import assert_budget
from apps.tests.security.fixtures import bearer_client
from apps.tests.test_insurance_r7 import API, InsuranceR7Base, add_rx, mk_claim

URL = f'{API}claims/reallocation-report/'
D1, D2 = date(2026, 11, 1), date(2026, 11, 30)


def at(day, hour=10):
    return timezone.make_aware(datetime(2026, 11, day, hour, 0))


def no_softech():
    boom = RuntimeError('SOFTECH must not be opened by the reallocation report')
    return [mock.patch('config.sybase.get_sybase_connection', side_effect=boom),
            mock.patch('config.sybase.get_branch_connection', side_effect=boom)]


class _Base(InsuranceR7Base):

    def setUp(self):
        super().setUp()
        self._patches = [p.start() for p in no_softech()]
        self.addCleanup(mock.patch.stopall)
        self.a = mk_claim(self.sub, 'RA-A', pf='2026-10-01', pt='2026-10-31')
        self.b = mk_claim(self.sub, 'RA-B', pf='2026-11-01', pt='2026-11-30')

    def exclude(self, rx, when, reason='خارج العقد'):
        e = m.InsuranceClaimExclusion.objects.create(prescription=rx, reason=reason,
                                                     excluded_by=self.admin_profile)
        m.InsuranceClaimExclusion.objects.filter(pk=e.pk).update(excluded_at=when)
        return e

    def manual(self, claim, doc, when, branch='160', net='100', day='2026-10-20', **kw):
        mrx = m.InsuranceClaimManualRx.objects.create(
            claim=claim, softech_docnumber=doc, softech_docdate=date.fromisoformat(day),
            softech_branchcode=branch, softech_personcode='4001', patient_name='مريض',
            local_before=Decimal(net), gross_before=Decimal(net), net_after=Decimal(net),
            position='after', added_by=self.admin_profile, reason='نقل', **kw)
        m.InsuranceClaimManualRx.objects.filter(pk=mrx.pk).update(added_at=when)
        return mrx

    def detailed(self, claim, doc, when, **kw):
        rx = add_rx(claim, doc, local='80', day='2026-11-05', is_manual=True, manual_position='before',
                    manual_reason='تفصيلية', added_by=self.admin_profile, **kw)
        ev = m.InsuranceAuditEvent.objects.create(claim=claim, action='manual_add', summary='x',
                                                  target_type='prescription', target_ref=doc)
        m.InsuranceAuditEvent.objects.filter(pk=ev.pk).update(at=when)
        return rx


class ClassificationTests(_Base):

    def test_moved_removed_added(self):
        moved_rx = add_rx(self.a, '1001', local='100', day='2026-10-20')
        self.exclude(moved_rx, at(3))
        self.manual(self.b, '1001', at(4))                               # excluded in A, re-added in B
        self.manual(self.b, '2002', at(5))                               # manual add, no exclusion
        self.exclude(add_rx(self.a, '3003', local='50', day='2026-10-21'), at(6))   # no re-add
        data = collect_reallocations(D1, D2)
        self.assertEqual([r['docnumber'] for r in data['moved']], ['1001'])
        mv = data['moved'][0]
        self.assertEqual((mv['from']['claim_number'], mv['to']['claim_number']), ('RA-A', 'RA-B'))
        self.assertEqual(mv['from_net'], Decimal('83.00'))
        self.assertEqual(mv['placement'], 'ملحق لاحق')
        self.assertEqual([r['docnumber'] for r in data['added']], ['2002'])
        self.assertIsNone(data['added'][0]['from'])
        self.assertEqual([r['docnumber'] for r in data['removed']], ['3003'])
        self.assertIsNone(data['removed'][0]['to'])

    def test_detailed_manual_add_pairs_with_exclusion(self):
        self.exclude(add_rx(self.a, '4004', local='80', day='2026-11-05'), at(2))
        self.detailed(self.b, '4004', at(3))
        data = collect_reallocations(D1, D2)
        self.assertEqual([r['docnumber'] for r in data['moved']], ['4004'])
        self.assertEqual(data['moved'][0]['add_kind'], 'إضافة يدوية (تفصيلية)')
        self.assertEqual(data['added'] + data['removed'], [])

    def test_same_claim_re_add_is_not_a_move_and_branches_never_merge(self):
        self.exclude(add_rx(self.b, '5005', local='10', day='2026-11-02'), at(2))
        self.manual(self.b, '5005', at(3), day='2026-11-02')             # same claim
        self.exclude(add_rx(self.a, '6006', local='10', branch='160'), at(2))
        self.manual(self.b, '6006', at(3), branch='170')                 # other branch = other receipt
        data = collect_reallocations(D1, D2)
        self.assertEqual(data['moved'], [])
        self.assertEqual(sorted((r['docnumber'], r['branch']) for r in data['removed']),
                         [('5005', '160'), ('6006', '160')])
        self.assertEqual(sorted((r['docnumber'], r['branch']) for r in data['added']),
                         [('5005', '160'), ('6006', '170')])

    def test_move_with_one_half_outside_range_still_moved(self):
        self.exclude(add_rx(self.a, '7007', local='10'), timezone.make_aware(datetime(2026, 10, 25, 9)))
        self.manual(self.b, '7007', at(4))
        data = collect_reallocations(D1, D2)
        self.assertEqual([r['docnumber'] for r in data['moved']], ['7007'])
        self.assertEqual(data['removed'], [])

    def test_month_changed_by_active_date_overlay(self):
        rx = add_rx(self.a, '8008', local='10', day='2026-10-31')
        self.exclude(rx, at(3))
        self.manual(self.b, '8008', at(4), day='2026-10-31')
        m.SoftechDateEditRun.objects.create(claim=self.b, docnumber='8008', branchcode='160',
                                            old_date=date(2026, 10, 31), new_date=date(2026, 11, 2))
        mv = collect_reallocations(D1, D2)['moved'][0]
        self.assertEqual((mv['softech_date'], mv['effective_date']), (date(2026, 10, 31), date(2026, 11, 2)))
        self.assertTrue(mv['month_changed'])
        m.SoftechDateEditRun.objects.update(overlay_active=False)       # overlay reverted
        mv = collect_reallocations(D1, D2)['moved'][0]
        self.assertFalse(mv['month_changed'])

    def test_softech_allocation_from_motalba_cache(self):
        self.manual(self.b, '9009', at(4))
        m.MotalbaCache.objects.create(personcode='4001', motalbano=77, branchcode='160', docnumber='9009',
                                      docdate=date(2026, 10, 20), doccode='115', ppersoncode='P1')
        r = collect_reallocations(D1, D2)['added'][0]
        self.assertEqual((r['motalba_nos'], r['softech_personcode'], r['softech_ppersoncode']),
                         ('77', '4001', 'P1'))
        self.assertEqual(r['softech_client'], 'جهة R7')


class DroppedManualTests(_Base):

    def test_manual_add_then_dropped_is_removed_only(self):
        self.manual(self.b, '6161', at(4), is_excluded=True)
        data = collect_reallocations(D1, D2)
        self.assertEqual(data['added'] + data['moved'], [])
        r = data['removed'][0]
        self.assertEqual((r['docnumber'], r['from']['claim_number'], r['to']), ('6161', 'RA-B', None))
        self.assertEqual(r['excluded_reason'], 'أُضيفت يدوياً ثم أُلغيت')
        self.assertEqual(data['summary']['sections']['removed']['count'], 1)


class ModeTests(_Base):

    def test_action_vs_claim_period(self):
        old = mk_claim(self.sub, 'RA-OLD', pf='2026-06-01', pt='2026-06-30')
        self.exclude(add_rx(old, '1111', local='10', day='2026-06-10'), at(5))     # acted in Nov, old claim
        self.exclude(add_rx(self.b, '2222', local='10', day='2026-11-10'),
                     timezone.make_aware(datetime(2026, 12, 1, 9)))                # Nov claim, acted Dec
        action = collect_reallocations(D1, D2, 'action')
        period = collect_reallocations(D1, D2, 'claim_period')
        self.assertEqual([r['docnumber'] for r in action['removed']], ['1111'])
        self.assertEqual([r['docnumber'] for r in period['removed']], ['2222'])

    def test_claim_filter(self):
        self.exclude(add_rx(self.a, '1212', local='10'), at(5))
        self.manual(self.b, '3434', at(5))
        data = collect_reallocations(D1, D2, claim_ids=[self.b.pk])
        self.assertEqual(data['removed'], [])
        self.assertEqual([r['docnumber'] for r in data['added']], ['3434'])


class EditsAndSummaryTests(_Base):

    def test_edits_sheet_lists_runs_in_range(self):
        rp = m.SoftechRepriceRun.objects.create(claim=self.b, docnumber='5001', branchcode='160',
                                                status='applied', new_prices={'111': '12.5'},
                                                net_delta=Decimal('-3.00'))
        m.SoftechRepriceEdit.objects.create(run=rp, node='HQ', table='stktrans', field='itemsaleprice',
                                            row_key={'itemcode': '111'}, before='15', after='12.5')
        m.SoftechRepriceRun.objects.create(claim=self.b, docnumber='5009', branchcode='160', status='preview')
        m.SoftechDateEditRun.objects.create(claim=self.b, docnumber='5002', branchcode='160',
                                            old_date=date(2026, 10, 30), new_date=date(2026, 11, 3))
        m.SoftechLineEditRun.objects.create(claim=self.b, docnumber='5003', branchcode='160',
                                            ops=[{'op': 'replace', 'from': '111', 'to': '222', 'qty': '1',
                                                  'old_qty': '1', 'price': '9', 'old_price': '10'}],
                                            net_delta=Decimal('-1.00'))
        out = m.SoftechLineEditRun.objects.create(claim=self.b, docnumber='5004', branchcode='160')
        m.SoftechLineEditRun.objects.filter(pk=out.pk).update(applied_at=at(1) - (at(2) - at(1)) * 40)
        add_line(add_rx(self.b, '5003', local='10', day='2026-11-04'), code='222', name='دواء جديد')
        for run_model in (m.SoftechRepriceRun, m.SoftechDateEditRun):
            run_model.objects.update(applied_at=at(7))
        m.SoftechLineEditRun.objects.filter(docnumber='5003').update(applied_at=at(7))
        edits = collect_reallocations(D1, D2)['edits']
        by_doc = {e['docnumber']: e for e in edits}
        self.assertEqual(set(by_doc), {'5001', '5002', '5003'})
        self.assertIn('111: 15→12.5', by_doc['5001']['before_after'])
        self.assertEqual(by_doc['5002']['before_after'], '2026-10-30 → 2026-11-03')
        self.assertEqual(by_doc['5002']['overlay'], 'نشط')
        self.assertIn('222 دواء جديد', by_doc['5003']['before_after'])
        self.assertEqual(by_doc['5003']['net_delta'], Decimal('-1.00'))

    def test_only_applied_or_reverted_edits_in_both_modes(self):
        for st in ('applying', 'failed', 'applied'):
            m.SoftechLineEditRun.objects.create(claim=self.b, docnumber=f'L-{st}', branchcode='160', status=st)
        m.SoftechDateEditRun.objects.create(claim=self.b, docnumber='D-failed', branchcode='160', status='failed',
                                            old_date=date(2026, 11, 1), new_date=date(2026, 11, 2))
        m.SoftechRepriceRun.objects.create(claim=self.b, docnumber='R-failed', branchcode='160', status='failed')
        for model in (m.SoftechLineEditRun, m.SoftechDateEditRun, m.SoftechRepriceRun):
            model.objects.update(applied_at=at(7))
        for mode in ('action', 'claim_period'):
            docs = {e['docnumber'] for e in collect_reallocations(D1, D2, mode)['edits']}
            self.assertEqual(docs, {'L-applied'}, mode)

    def test_summary_totals_equal_sections(self):
        self.exclude(add_rx(self.a, '1001', local='100'), at(3))
        self.manual(self.b, '1001', at(4), net='100')
        self.manual(self.b, '2002', at(5), net='40', branch='170')
        self.exclude(add_rx(self.a, '3003', local='50'), at(6))
        data = collect_reallocations(D1, D2)
        s = data['summary']
        for name in ('moved', 'removed', 'added'):
            self.assertEqual(s['sections'][name]['count'], len(data[name]))
            self.assertEqual(s['sections'][name]['net_after'], sum(r['net_after'] for r in data[name]))
        self.assertEqual(s['grand']['net_after'], sum(v['net_after'] for v in s['sections'].values()))
        self.assertEqual(s['grand']['net_after'], sum(v['net_after'] for v in s['branches'].values()))
        self.assertEqual(s['grand']['net_after'], Decimal('100') + Decimal('40') + Decimal('41.50'))


def add_line(rx, code, name):
    return m.InsuranceClaimLine.objects.create(
        prescription=rx, softech_itemcode=code, item_name=name, item_category=m.ITEM_CATEGORY_LOCAL,
        quantity=1, unit_price=10, line_total=10, discount_pct=0, discount_amt=0, net_amount=10,
        softech_imported_flag=False, softech_store_classif='10')


class EndpointTests(_Base):

    def test_bad_dates_400(self):
        for q in ({}, {'date_from': '2026-11-01'}, {'date_from': 'x', 'date_to': '2026-11-30'},
                  {'date_from': '2026-11-30', 'date_to': '2026-11-01'},
                  {'date_from': '2026-11-01', 'date_to': '2026-11-30', 'mode': 'nope'},
                  {'date_from': '2026-11-01', 'date_to': '2026-11-30', 'claim': 'a'}):
            self.assertEqual(self.api.get(URL, q).status_code, 400, q)

    def test_403_without_insurance_permission(self):
        c = bearer_client(make_user('ra_sales', role='salesperson')[0])
        self.assertEqual(c.get(URL, {'date_from': '2026-11-01', 'date_to': '2026-11-30'}).status_code, 403)

    def test_workbook_three_rtl_sheets(self):
        self.exclude(add_rx(self.a, '1001', local='100', patient='=HYPERLINK("x")'), at(3))
        self.manual(self.b, '1001', at(4))
        r = self.api.get(URL, {'date_from': '2026-11-01', 'date_to': '2026-11-30'})
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertIn('attachment', r['Content-Disposition'])
        wb = openpyxl.load_workbook(io.BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ['إعادة التوزيع', 'تعديلات سوفتك', 'ملخص'])
        self.assertTrue(all(ws.sheet_view.rightToLeft for ws in wb.worksheets))
        cells = [c.value for row in wb.worksheets[0].iter_rows() for c in row if isinstance(c.value, str)]
        self.assertIn('#1001', cells)
        self.assertFalse(any(v.startswith('=') for v in cells))        # formulas neutralised

    def test_no_softech_connection_opened(self):
        self.manual(self.b, '2002', at(5))
        self.assertEqual(self.api.get(URL, {'date_from': '2026-11-01', 'date_to': '2026-11-30'}).status_code, 200)
        for p in self._patches:
            p.assert_not_called()


def xlsx_rows(resp):
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    return sum(1 for row in wb.worksheets[0].iter_rows(values_only=True)
               if row and isinstance(row[1], str) and row[1].startswith('#'))


class ReallocationBudgetTests(_Base):

    def test_budget(self):
        n = [0]
        m.SoftechRepriceRun.objects.create(claim=self.b, docnumber='1', branchcode='160', status='applied')

        def grow(k=12):
            for _ in range(k):
                n[0] += 1
                doc = str(20000 + n[0])
                self.exclude(add_rx(self.a, doc, local='10'), at(3))
                self.manual(self.b, doc, at(4))
                self.manual(self.b, str(30000 + n[0]), at(4))
                self.detailed(self.b, str(40000 + n[0]), at(4))
                m.SoftechDateEditRun.objects.create(claim=self.b, docnumber=doc, branchcode='160',
                                                    old_date=date(2026, 10, 20), new_date=date(2026, 11, 1))
                m.SoftechLineEditRun.objects.create(claim=self.b, docnumber=doc, branchcode='160',
                                                    ops=[{'op': 'omit', 'itemcode': '111'}])
        grow(2)
        assert_budget(self, 'insurance/claims/reallocation-report', self.api,
                      f'{URL}?date_from=2026-11-01&date_to=2026-12-31', grow=grow, min_rows=36,
                      rows_of=xlsx_rows)

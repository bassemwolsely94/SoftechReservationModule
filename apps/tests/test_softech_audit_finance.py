"""SOFTECH logic audit 2026-12-16, Task 4 — finance & BI figures (FRD-1/2/3/6/7/8/9/12).

SOFTECH is never touched: every SOFTECH read is patched or runs on a fake connection that only records
the SQL it is given."""
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.test import SimpleTestCase, TestCase

from apps.bi import actuals
from apps.finance.engine.sync_engine import COGS_SOURCE, FinanceSyncEngine
from apps.finance.gl.periods import month_period
from apps.finance.models import FinancialSnapshot, GLBranchCost, TreasuryMovement
from apps.finance.queries import sybase_accounting, sybase_finance, sybase_gl

from .factories import make_branch, make_branch2

SNAP = 'apps.finance.engine.sync_engine.get_monthly_branch_snapshot'
SYNC_COST = 'apps.finance.gl.branch_cost.sync_branch_cost'
CONN = object()   # never used: every SOFTECH read is patched


class _Cur:
    def __init__(self, log, rows=()):
        self.log, self.rows, self.description = log, list(rows), [('x',)]

    def execute(self, sql, *a, **k):
        self.log.append(sql)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return None


class _Conn:
    """Records every SQL; returns no rows."""
    def __init__(self):
        self.log = []

    def cursor(self):
        return _Cur(self.log)

    def close(self):
        pass


def _row(code, sales_net, returns_net='0', returns_gross=None):
    return {'branchcode': code, 'total_sales_gross': sales_net, 'total_sales_net': sales_net,
            'total_sales_returns': returns_gross if returns_gross is not None else returns_net,
            'total_sales_returns_net': returns_net,
            'total_purchases_gross': '9999', 'total_purchases_net': '9999',
            'total_purchase_returns': '0', 'total_tax': '0'}


def _cost(y, m, code, net):
    return GLBranchCost.objects.create(year=y, month=m, branch_code=code, sales_cost=net, return_cost=0,
                                       net_cost=net, sales_value=0, return_value=0, net_value=0,
                                       synced_at='2026-12-16T00:00:00Z')


def _engine(y=2026, m=3, **kw):
    return FinanceSyncEngine(y, m, skip_coa=True, skip_journal=True, skip_inventory=True,
                             skip_expenses=True, skip_treasury=True, sybase_conn=CONN, **kw)


# ── FRD-1 / FRD-2: snapshot cost of sales and VAT basis ──────────────────────────────────────────────

class SnapshotCostOfSalesTests(TestCase):

    def setUp(self):
        self.a = make_branch(softech_id='130')
        self.b = make_branch2(softech_id='140')

    def test_cogs_is_softech_cost_of_sales_not_purchases(self):
        _cost(2026, 3, '130', D('600'))
        _cost(2026, 3, '140', D('250'))
        _cost(2026, 3, '100', D('50'))      # HQ store — company total only
        with mock.patch(SNAP, return_value=[_row('130', '1000', '40'), _row('140', '400')]), \
                mock.patch(SYNC_COST) as sync:
            _engine().run()
        sync.assert_called_once()
        self.assertEqual(sync.call_args[0][:2], (date(2026, 3, 1), date(2026, 3, 31)))
        a = FinancialSnapshot.objects.get(branch=self.a)
        self.assertEqual(a.net_revenue, D('960'))             # FRD-2: VAT-excl sales − VAT-excl returns
        self.assertEqual(a.cogs, D('600'))                    # not 9999 of purchases
        self.assertEqual(a.gross_profit, D('360'))
        self.assertEqual(a.gross_margin_pct, D('37.50'))
        self.assertIn(COGS_SOURCE, a.data_sources)
        self.assertTrue(a.is_complete)
        company = FinancialSnapshot.objects.get(period__year=2026, period__month=3, branch=None)
        self.assertEqual(company.cogs, D('900'))              # every code, HQ store included
        self.assertEqual(company.gross_profit, D('1360') - D('900'))

    def test_returns_netted_on_vat_exclusive_basis(self):
        _cost(2026, 3, '130', D('0'))
        with mock.patch(SNAP, return_value=[_row('130', '1000', returns_net='87', returns_gross='100')]), \
                mock.patch(SYNC_COST):
            _engine().run()
        a = FinancialSnapshot.objects.get(branch=self.a)
        self.assertEqual(a.net_revenue, D('913'))             # 1000 − 87, never − the VAT-incl 100
        self.assertEqual(a.returns_value, D('100'))

    def test_no_cost_rows_leaves_gross_profit_zero_and_incomplete(self):
        with mock.patch(SNAP, return_value=[_row('130', '1000')]), mock.patch(SYNC_COST):
            _engine().run()
        a = FinancialSnapshot.objects.get(branch=self.a)
        self.assertEqual((a.cogs, a.gross_profit, a.gross_margin_pct), (D('0'), D('0'), D('0')))
        self.assertFalse(a.is_complete)
        self.assertNotIn(COGS_SOURCE, a.data_sources)

    def test_failed_cost_refresh_keeps_stored_cost(self):
        _cost(2026, 3, '130', D('300'))
        with mock.patch(SNAP, return_value=[_row('130', '1000')]), \
                mock.patch(SYNC_COST, side_effect=RuntimeError('SOFTECH down')):
            _engine().run()
        self.assertEqual(FinancialSnapshot.objects.get(branch=self.a).cogs, D('300'))


class SnapshotSqlTests(SimpleTestCase):

    def test_snapshot_sql_uses_softech_vat_case_on_sales_and_returns(self):
        conn = _Conn()
        sybase_finance.get_monthly_branch_snapshot(2026, 3, conn=conn)
        sql = conn.log[0]
        expr = sybase_finance.softech_net_ex_vat()
        self.assertIn('case additionaldiscp when 0.0 then transprice_total', expr)
        self.assertIn('transqty * itemsalestax', expr)
        self.assertIn('total_sales_returns_net', sql)
        self.assertEqual(sql.count(expr), 5)   # sales net, returns net, tax, signed net (+ and −)

    def test_sales_lines_net_revenue_uses_the_case(self):
        conn = _Conn()
        sybase_finance.get_sales_by_month(2026, 3, conn=conn)
        self.assertIn(sybase_finance.softech_net_ex_vat('t'), conn.log[0])


# ── FRD-1: BI actuals cost of sales ────────────────────────────────────────────────────────────────

class BiCostOfSalesTests(TestCase):

    def setUp(self):
        self.a = make_branch(softech_id='130')

    def _snap(self, branch, sales, cogs, marked):
        FinancialSnapshot.objects.create(
            period=month_period(date(2025, 5, 1)), branch=branch, net_revenue=D(sales), cogs=D(cogs),
            data_sources=['stktrans', COGS_SOURCE] if marked else ['stktrans'])

    def test_glbranchcost_wins_over_snapshot(self):
        self._snap(self.a, '1000', '9999', marked=False)
        self._snap(None, '1200', '9999', marked=False)
        _cost(2025, 5, '130', D('700'))
        _cost(2025, 5, '100', D('80'))
        _cost(2025, 5, 'ZZ', D('5'))        # unknown code → company level
        v = actuals._softech_values(2025, 5)
        self.assertEqual(v[self.a.pk]['cost_of_sales'], D('700'))
        self.assertEqual(v[None]['cost_of_sales'], D('85'))
        self.assertEqual(v[None]['net_sales'], D('200'))

    def test_unmarked_snapshot_cost_never_used(self):
        self._snap(self.a, '1000', '9999', marked=False)
        v = actuals._softech_values(2025, 5)
        self.assertNotIn('cost_of_sales', v[self.a.pk])
        self.assertEqual(v[self.a.pk]['net_sales'], D('1000'))

    def test_marked_snapshot_cost_used_without_glbranchcost(self):
        self._snap(self.a, '1000', '640', marked=True)
        self.assertEqual(actuals._softech_values(2025, 5)[self.a.pk]['cost_of_sales'], D('640'))


# ── FRD-6 / FRD-7: treasury movements ──────────────────────────────────────────────────────────────

AGG = 'apps.finance.queries.sybase_accounting.get_branchesales_monthly_aggregated'
VOU = 'apps.finance.queries.sybase_accounting.get_vouchers_for_cashflow'
PT = 'apps.finance.queries.sybase_accounting.get_paymenttypes_dict'
BANKS = 'apps.finance.queries.sybase_accounting.get_banks_balance_dict'


class TreasuryTests(TestCase):

    def setUp(self):
        self.a = make_branch(softech_id='130')
        self.period = month_period(date(2026, 3, 1))

    def _run(self, agg, vou):
        with mock.patch(AGG, return_value=agg), mock.patch(VOU, return_value=vou), \
                mock.patch(PT, return_value={}), mock.patch(BANKS, return_value={}):
            _engine()._sync_treasury_payments(self.period)

    @staticmethod
    def _agg(pt, net):
        return {'branchcode': '130', 'paymenttype': pt, 'total_payments': net}

    def test_tenders_signed_and_non_cash_skipped(self):
        TreasuryMovement.objects.create(softech_number='BSALES-2026-03-130-25', movement_date=date(2026, 3, 1),
                                        direction='in', amount=D('50'), period=self.period,
                                        source_table='branchesales')
        self._run([self._agg('30', '700'), self._agg('40', '-20'), self._agg('10', '900'),
                   self._agg('25', '50'), self._agg('60', '3')], [])
        got = {t.softech_number: (t.direction, t.amount, t.payment_method)
               for t in TreasuryMovement.objects.filter(source_table='branchesales')}
        self.assertEqual(got, {'BSALES-2026-03-130-30': ('in', D('700'), 'cash'),
                               'BSALES-2026-03-130-40': ('out', D('20'), 'card')})

    def test_vouchers_direction_from_cheqtype_and_key_per_branch_and_date(self):
        TreasuryMovement.objects.create(softech_number='CHQ-55', movement_date=date(2026, 3, 1),
                                        direction='in', amount=D('1'), period=self.period,
                                        source_table='cheques')
        rows = [{'cheqsno': '55', 'cheqdate': date(2026, 3, 4), 'cheqvalue': '100', 'cheqtype': '20',
                 'branchcode': '130', 'financialdoccode': '10', 'ptcode': '20', 'personcode': '4471',
                 'bankcode': '40', '_direction': 'out'},
                {'cheqsno': '55', 'cheqdate': date(2026, 3, 9), 'cheqvalue': '30', 'cheqtype': '10',
                 'branchcode': '100', 'financialdoccode': '20', 'ptcode': '10', 'personcode': '9001',
                 'bankcode': '04', '_direction': 'in'}]
        self._run([], rows)
        got = {t.softech_number: (t.direction, t.amount, t.payment_method, t.party_type)
               for t in TreasuryMovement.objects.filter(source_table='cheques')}
        self.assertEqual(got, {'CHQ-130-55-20260304': ('out', D('100'), 'cash', 'supplier'),
                               'CHQ-100-55-20260309': ('in', D('30'), 'cheque', 'customer')})

    def test_empty_read_changes_nothing(self):
        TreasuryMovement.objects.create(softech_number='BSALES-2026-03-130-30', movement_date=date(2026, 3, 1),
                                        direction='in', amount=D('5'), period=self.period,
                                        source_table='branchesales')
        self._run([{'_error': 'down'}], [])
        self.assertTrue(TreasuryMovement.objects.filter(softech_number='BSALES-2026-03-130-30').exists())


class TreasurySqlTests(SimpleTestCase):

    def test_branchesales_aggregate_signs_by_doccode(self):
        conn = _Conn()
        sybase_accounting.get_branchesales_monthly_aggregated(2026, 3, conn=conn)
        sql = conn.log[0]
        self.assertIn("doccode IN ('115', '30')", sql)
        self.assertIn("ELSE -ISNULL(paymentvalue, 0) END", sql)
        self.assertNotIn('paymentvalue > 0', sql)

    def test_vouchers_sql_and_direction(self):
        conn = _Conn()
        sybase_accounting.get_vouchers_for_cashflow(2026, 3, conn=conn)
        sql = conn.log[0]
        self.assertIn("financialdoccode <> '90'", sql)
        self.assertIn("personcode NOT IN ('-170', '-180', '-181')", sql)
        self.assertNotIn("cheqtype = '20'", sql)

    def test_real_softech_paymenttype_codes(self):
        self.assertEqual(sybase_accounting._map_payment_method('30'), 'cash')
        self.assertEqual(sybase_accounting._map_payment_method('40'), 'card')
        self.assertEqual(sybase_accounting._map_payment_method('1'), 'other')   # no such SOFTECH code


# ── FRD-8: voucher deductions in the GL treasury reader ────────────────────────────────────────────

class DeductionsTests(SimpleTestCase):

    def test_sql_reads_softech_deductions(self):
        sql = sybase_gl.sql_cheques(date(2026, 3, 1), date(2026, 3, 31))
        for col in ('cheqvaluediscount', 'cheqvaluetax', 'cheqvaluedamgha', 'cheqvalueother'):
            self.assertIn(col, sql)

    def test_rules_offer_the_field(self):
        from apps.finance.gl.rules import SOURCE_FIELDS
        self.assertIn('deductions', SOURCE_FIELDS['supplier_payments'])
        self.assertIn('deductions', SOURCE_FIELDS['customer_collections'])
        self.assertNotIn('deductions', SOURCE_FIELDS['cheque_maturity'])


class DeductionsReaderTests(TestCase):

    @staticmethod
    def _chq(sno, ptcode, deductions, fdc='10'):
        from datetime import datetime
        return {'cheqsno': sno, 'branchcode': '100', 'financialdoccode': fdc, 'cheqtype': '10', 'cheqno': '',
                'cheqdate': datetime(2026, 3, 5), 'cheqregisterdate': None, 'bankcode': '04',
                'personcode': '9001', 'ptcode': ptcode, 'cheqvalue': D('100'), 'chequenote': '',
                'tf_branchcode': None, 'tf_bankcode': None, 'tf_cheqsno': None, 'banktype': '1',
                'tf_type': None, 'has_expense': 0, 'deductions': deductions}

    def test_deductions_only_when_not_zero(self):
        from apps.finance.gl.sources import treasury
        rows = [self._chq('1', '10', D('14.50')), self._chq('2', '10', D('0')), self._chq('3', '30', D('9'))]
        fetch = mock.Mock(return_value=rows)
        docs = {d.source_key: d for d in treasury._build(date(2026, 3, 1), date(2026, 3, 31), fetch)}
        self.assertEqual(docs['chq:100:1'].amounts, {'amount': D('100.00'), 'deductions': D('14.50')})
        self.assertEqual(docs['chq:100:2'].amounts, {'amount': D('100.00')})   # hash unchanged
        self.assertEqual(docs['chq:100:3'].amounts, {'amount': D('100.00')})   # treasury_other: none


# ── FRD-9 / FRD-12: A/P voucher direction and party type ───────────────────────────────────────────

def _vou(**kw):
    row = {'branchcode': '130', 'cheqsno': '51703', 'cheqno': '451', 'financialdoccode': '10',
           'cheqtype': '20', 'cheqdate': '2026-09-18 00:00:00', 'bankcode': '40', 'personcode': '4471',
           'cheqvalue': '100', 'ptcode': '20'}
    row.update(kw)
    return row


class ApDirectionTests(TestCase):

    def test_supplier_refund_is_money_in_and_raises_owed(self):
        from apps.finance import recon_ingest
        from apps.finance.models import Payment, ReconParty
        from apps.finance.recon_balances import ap_balance_as_of, ap_balances_as_of, reconciliation_equation
        recon_ingest.ingest(vouchers=[_vou(cheqsno='1', cheqvalue='100'),
                                      _vou(cheqsno='2', cheqvalue='30', cheqtype='10')],
                            party_type='supplier')
        self.assertEqual(Payment.objects.get(cheqsno=1).direction, 'out')
        self.assertEqual(Payment.objects.get(cheqsno=2).direction, 'in')
        party = ReconParty.objects.get(softech_personcode='4471')
        party.opening_balance = D('500')
        party.save()
        self.assertEqual(reconciliation_equation(party)['payments'], D('70'))
        self.assertEqual(reconciliation_equation(party)['expected_closing'], D('430'))
        self.assertEqual(ap_balance_as_of(party, date(2026, 12, 31)), D('430'))
        self.assertEqual(ap_balances_as_of([party], date(2026, 12, 31))[party.pk], D('430'))

    def test_other_ptcodes_are_not_customers(self):
        from apps.finance import recon_ingest
        from apps.finance.models import Payment
        stats = recon_ingest.ingest(vouchers=[_vou(cheqsno='5', ptcode='30')], party_type=None)
        self.assertEqual(stats['vouchers'], 0)
        self.assertFalse(Payment.objects.filter(cheqsno=5).exists())
        recon_ingest.ingest(vouchers=[_vou(cheqsno='6', ptcode='10', cheqtype='10')], party_type=None)
        p = Payment.objects.get(cheqsno=6)
        self.assertEqual((p.party_type, p.direction), ('customer', 'in'))

    def test_customer_voucher_query_uses_ptcode_10(self):
        from apps.finance.queries import sybase_reconciliation as sr
        with mock.patch.object(sr, '_rows', return_value=[]) as rows:
            sr.get_vouchers('customer', '2026-01-01', '2026-01-31')
        sql, params = rows.call_args[0][:2]
        self.assertIn('p.ptcode = ?', sql)
        self.assertNotIn('p.ptcode <> ?', sql)
        self.assertIn('10', params)


# ── Fix round 1 (review I1 / I3) ───────────────────────────────────────────────────────────────────

class WithTotalsCostMissingTests(SimpleTestCase):

    def test_cost_missing_blanks_both_totals_never_profit_equals_sales(self):
        v = {'net_sales': D('1000'), 'general_expenses': D('100')}
        self.assertEqual(actuals.with_totals(v)['gross_profit'], D('1000'))   # the old trap
        out = actuals.with_totals(v, cost_missing=True)
        self.assertIsNone(out['gross_profit'])
        self.assertIsNone(out['net_profit'])
        self.assertEqual(out['net_sales'], D('1000'))


class BiCostMissingGridTests(TestCase):
    """I1: a SOFTECH month rebuilt before its GLBranchCost exists shows blank profit and a label."""

    def setUp(self):
        from apps.bi.models import BranchHistory
        self.a = make_branch(softech_id='130')
        BranchHistory.objects.create(branch=self.a, opened=date(2020, 1, 1), source='manual')
        FinancialSnapshot.objects.create(period=month_period(date(2025, 5, 1)), branch=self.a,
                                         net_revenue=D('1000'), cogs=D('9999'), data_sources=['stktrans'])

    def _line(self, grid, code):
        return next(ln for ln in grid['lines'] if ln['code'] == code)

    def test_month_without_cost_is_flagged_and_profit_blank_until_cost_synced(self):
        from apps.bi import grid
        actuals.build_month(2025, 5)
        self.assertEqual(actuals.cost_missing_months(2025), {5})
        g = grid.year_grid(2025)
        self.assertEqual(g['cost_missing_months'], [5])
        self.assertEqual(self._line(g, 'net_sales')['values'][4], '1000.00')
        self.assertIsNone(self._line(g, 'gross_profit')['values'][4])
        self.assertIsNone(self._line(g, 'gross_profit')['total'])
        self.assertIsNone(self._line(g, 'net_profit')['values'][4])
        rows = {r['branch_code']: r for r in grid.branch_year_totals(2025)}
        self.assertIsNone(rows['130']['values']['gross_profit'])

        _cost(2025, 5, '130', D('700'))
        actuals.build_month(2025, 5)
        self.assertEqual(actuals.cost_missing_months(2025), set())
        g = grid.year_grid(2025)
        self.assertEqual(g['cost_missing_months'], [])
        self.assertEqual(self._line(g, 'gross_profit')['values'][4], '300.00')
        self.assertEqual(self._line(g, 'gross_profit')['total'], '300.00')

    def test_export_marks_the_month(self):
        import io
        import openpyxl
        from apps.bi import grid
        actuals.build_month(2025, 5)
        ws = openpyxl.load_workbook(io.BytesIO(grid.export_xlsx(2025, 'system'))).active
        marks = [r for r in ws.iter_rows(values_only=True) if r[0] == '(التكلفة لم تُزامن بعد)']
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0][5], 'بلا تكلفة')


class FinanceCostBasisApiTests(TestCase):
    """I1: a snapshot whose cost is not SOFTECH's is never complete and shows no profit figure."""

    def setUp(self):
        from .factories import make_admin
        _, _, self.client = make_admin('fin_cost_basis')
        self.p3 = month_period(date(2026, 3, 1))
        self.p4 = month_period(date(2026, 4, 1))

    def _snap(self, period, **kw):
        base = dict(period=period, branch=None, gross_revenue=D('1200'), returns_value=D('100'),
                    net_revenue=D('1000'), cogs=D('600'), gross_profit=D('400'),
                    gross_margin_pct=D('40'), net_profit=D('300'), net_margin_pct=D('30'),
                    operating_profit=D('300'), is_complete=True)
        base.update(kw)
        return FinancialSnapshot.objects.create(**base)

    def test_legacy_snapshot_is_labelled_and_profit_blank(self):
        s = self._snap(self.p3, data_sources=['stktrans', 'dailyexpenses'])   # written before FRD-1
        self.assertEqual(s.cost_basis, 'legacy')
        self.assertFalse(s.complete)
        r = self.client.get('/api/finance/pnl/', {'year': 2026, 'month': 3})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['is_complete'])
        self.assertEqual(r.data['cost_basis'], 'legacy')
        self.assertTrue(r.data['cost_basis_label'])
        self.assertIsNone(r.data['gross_profit'])
        self.assertIsNone(r.data['net_profit'])
        self.assertIsNone(r.data['cogs']['cogs'])
        self.assertEqual(r.data['cogs']['net_purchases'], s.net_purchases)   # memo line stays

    def test_missing_cost_snapshot(self):
        s = self._snap(self.p3, cogs=D('0'), gross_profit=D('0'), is_complete=False, data_sources=['stktrans'])
        self.assertEqual(s.cost_basis, 'missing')
        r = self.client.get('/api/finance/dashboard/', {'year': 2026, 'month': 3})
        self.assertEqual(r.data['cost_basis'], 'missing')
        self.assertIsNone(r.data['gross_profit'])
        self.assertIsNone(r.data['gross_margin_pct'])

    def test_softech_snapshot_complete_and_trend_flags_mixed_basis(self):
        self._snap(self.p3, data_sources=['stktrans'])                               # legacy month
        self._snap(self.p4, data_sources=['stktrans', COGS_SOURCE])                  # re-synced month
        r = self.client.get('/api/finance/pnl/', {'year': 2026, 'month': 4})
        self.assertTrue(r.data['is_complete'])
        self.assertEqual(r.data['cost_basis'], 'softech')
        self.assertEqual(r.data['cogs']['cogs'], D('600'))
        self.assertEqual(r.data['gross_profit'], D('400'))
        d = self.client.get('/api/finance/dashboard/', {'year': 2026, 'month': 4}).data
        self.assertTrue(d['trend_mixed_basis'])
        by_month = {t['period__month']: t for t in d['monthly_trend']}
        self.assertEqual(by_month[3]['cost_basis'], 'legacy')
        self.assertIsNone(by_month[3]['gross_profit'])
        self.assertEqual(by_month[4]['gross_profit'], D('400'))

    def test_snapshot_list_serializer_blanks_cost_fields(self):
        self._snap(self.p3, data_sources=['stktrans'])
        r = self.client.get('/api/finance/snapshots/', {'year': 2026})
        row = (r.data.get('results', r.data))[0]
        self.assertFalse(row['is_complete'])
        self.assertIsNone(row['gross_profit'])
        self.assertEqual(row['cost_basis'], 'legacy')


class ApDirectionPreExistingRowTests(TestCase):
    """I3: rows mirrored before the FRD-9 ingest fix carry the party's normal direction; the sign is
    read from cheqtype at query time, so they need no re-ingest."""

    def test_old_row_with_party_direction_signed_by_cheqtype(self):
        from apps.finance import recon_ingest
        from apps.finance.models import Payment, ReconParty
        from apps.finance.recon_balances import (ap_balance_as_of, ap_balances_as_of,
                                                 build_ledger_timeline, reconciliation_equation, settled)
        recon_ingest.ingest(vouchers=[_vou(cheqsno='1', cheqvalue='100'),
                                      _vou(cheqsno='2', cheqvalue='30', cheqtype='10')],
                            party_type='supplier')
        Payment.objects.filter(cheqsno=2).update(direction='out')   # the pre-fix stored direction
        party = ReconParty.objects.get(softech_personcode='4471')
        party.opening_balance = D('500')
        party.save()
        refund = Payment.objects.get(cheqsno=2)
        self.assertEqual(settled(refund, 'supplier'), D('-30'))
        self.assertEqual(reconciliation_equation(party)['payments'], D('70'))
        self.assertEqual(ap_balance_as_of(party, date(2026, 12, 31)), D('430'))
        self.assertEqual(ap_balances_as_of([party], date(2026, 12, 31))[party.pk], D('430'))
        self.assertTrue(build_ledger_timeline(party))

    def test_blank_cheqtype_falls_back_to_stored_direction(self):
        from apps.finance import recon_ingest
        from apps.finance.models import Payment, ReconParty
        from apps.finance.recon_balances import ap_balances_as_of, settled
        recon_ingest.ingest(vouchers=[_vou(cheqsno='7', cheqvalue='40')], party_type='supplier')
        Payment.objects.filter(cheqsno=7).update(cheqtype='')
        party = ReconParty.objects.get(softech_personcode='4471')
        self.assertEqual(settled(Payment.objects.get(cheqsno=7), 'supplier'), D('40'))
        self.assertEqual(ap_balances_as_of([party], date(2026, 12, 31))[party.pk],
                         (party.opening_balance or D('0')) - D('40'))


class ApReportsDirectionTests(TestCase):
    """Final review I-2: 'incomplete payments' and 'paid on time' read the voucher direction from
    cheqtype like the A/P balance, so a supplier refund mirrored before the FRD-9 ingest fix (stored
    'out') and one mirrored after it (stored 'in') are both left out, and a real payment stays in."""

    def setUp(self):
        from apps.finance.models import APInvoice, Payment, ReconParty
        self.party = ReconParty.objects.create(party_type='supplier', softech_personcode='565', name='مورد')
        self.inv = APInvoice.objects.create(party=self.party, branchcode='130', doccode='10', docnumber='1',
                                            docdate=date(2026, 8, 1), doc_value=D('1000'), doc_value_pay=D('1000'),
                                            party_type='supplier')

        def pay(no, cheqtype, direction):
            return Payment.objects.create(party=self.party, branchcode='130', cheqsno=no, cheqtype=cheqtype,
                                          direction=direction, party_type='supplier',
                                          voucher_date=date(2026, 8, 10), amount=D('100'), is_unallocated=True)
        self.payment = pay(10, '20', 'out')
        self.old_refund = pay(11, '10', 'out')        # pre-existing row: stored the party's normal direction
        self.new_refund = pay(12, '10', 'in')         # re-ingested after FRD-9

    def test_partial_payments_ignores_refunds_old_and_new(self):
        from apps.finance import recon_reports as R
        from apps.finance.models import Allocation
        for p in (self.payment, self.old_refund, self.new_refund):     # each voucher part-used
            Allocation.objects.create(payment=p, invoice=self.inv, amount=D('40'), origin='softech')
        _, pay_rows = R.partial_payments()
        self.assertEqual([p['voucher'] for p in pay_rows], ['130/10'])

    def test_on_time_paid_and_linked_ignore_refunds_old_and_new(self):
        from apps.finance.models import Allocation
        from apps.finance.supplier_terms import on_time
        for p in (self.payment, self.old_refund, self.new_refund):
            Allocation.objects.create(payment=p, invoice=self.inv, amount=D('100'), origin='softech')
        rows = {r['personcode']: r for r in on_time(as_of=date(2026, 8, 31))}
        self.assertEqual((rows['565']['paid_value'], rows['565']['linked_value']), (D('100'), D('100')))

    def test_direction_q_prefix_matches_money_direction(self):
        from apps.finance.models import Allocation, Payment
        from apps.finance.recon_balances import direction_q, money_direction
        for p in (self.payment, self.old_refund, self.new_refund):
            Allocation.objects.create(payment=p, invoice=self.inv, amount=D('100'), origin='softech')
        for d in ('in', 'out'):
            want = {p.pk for p in Payment.objects.all() if money_direction(p) == d}
            self.assertEqual(set(Payment.objects.filter(direction_q(d)).values_list('pk', flat=True)), want)
            self.assertEqual(set(Allocation.objects.filter(direction_q(d, 'payment__'))
                                 .values_list('payment_id', flat=True)), want)

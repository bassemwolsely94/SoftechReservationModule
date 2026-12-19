"""
apps/tests/test_purchase_expiry_audit.py

Tests for the Purchase-Expiry Physical Audit engine (apps/batches/expiry_audit.py).

The engine reads SOFTECH only inside run_backfill() and the default stock
resolver; audit_candidates() and the pure helpers are exercised here WITHOUT any
Sybase connection — DB tests populate the PurchaseExpiryEntry mirror directly and
inject a fake stock fetcher, so the core selection logic ("purchase-entry trigger
∩ currently-in-stock") is verified deterministically.
"""
import datetime as _dt
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.batches.expiry_audit import (
    _month_chunks, _valid_expiry, _clean_docnumber, _compute_risk,
    resolve_main_suppliers, audit_candidates, supplier_scorecard, rebalance_suggest,
    detect_short_dated, expiry_prone_items, _markdown_reco, remind_markdown_reversals,
)
from apps.batches.stock_expiry import stock_expiry_report, stock_expiry_summary
from apps.batches.models import PurchaseExpiryEntry
from apps.procurement.models import SupplierSegmentation
from apps.catalog.models import Item


# ── Pure helpers (no DB) ──────────────────────────────────────────────────────

class PureHelperTests(SimpleTestCase):

    def test_month_chunks_span_and_bounds(self):
        chunks = list(_month_chunks(_dt.date(2024, 1, 15), _dt.date(2024, 3, 10)))
        # Jan (from the 15th), full Feb, Mar (to the 11th exclusive)
        self.assertEqual(chunks[0], ('2024-01-15', '2024-02-01'))
        self.assertEqual(chunks[1], ('2024-02-01', '2024-03-01'))
        self.assertEqual(chunks[2], ('2024-03-01', '2024-03-11'))

    def test_month_chunks_single_month(self):
        chunks = list(_month_chunks(_dt.date(2023, 6, 1), _dt.date(2023, 6, 30)))
        self.assertEqual(chunks, [('2023-06-01', '2023-07-01')])

    def test_month_chunks_year_boundary(self):
        chunks = list(_month_chunks(_dt.date(2023, 12, 1), _dt.date(2024, 1, 31)))
        self.assertEqual(chunks[0], ('2023-12-01', '2024-01-01'))
        self.assertEqual(chunks[1], ('2024-01-01', '2024-02-01'))

    def test_valid_expiry_guards_sentinels(self):
        self.assertTrue(_valid_expiry(_dt.date(2025, 6, 30)))
        self.assertFalse(_valid_expiry(_dt.date(1900, 1, 1)))   # SOFTECH sentinel
        self.assertFalse(_valid_expiry(None))

    def test_clean_docnumber_strips_float_suffix(self):
        self.assertEqual(_clean_docnumber('64550.0'), '64550')
        self.assertEqual(_clean_docnumber('64550'), '64550')
        self.assertEqual(_clean_docnumber(None), '')

    def test_fifo_oldest_date(self):
        from apps.batches.expiry_audit import _fifo_oldest_date
        # newest-first: small recent top-up on top of a big old batch
        arr = [(_dt.date(2026, 8, 1), Decimal('10')),
               (_dt.date(2025, 9, 1), Decimal('100'))]
        # 50 on hand → old batch still contributes → oldest unit = Sep-2025
        self.assertEqual(_fifo_oldest_date(arr, Decimal('50')), _dt.date(2025, 9, 1))
        # 8 on hand → covered by the recent top-up alone → fresh
        self.assertEqual(_fifo_oldest_date(arr, Decimal('8')), _dt.date(2026, 8, 1))
        # no arrivals → None; arrivals < qty → earliest (oldest)
        self.assertIsNone(_fifo_oldest_date([], Decimal('5')))
        self.assertEqual(_fifo_oldest_date(arr, Decimal('999')), _dt.date(2025, 9, 1))

    def test_compute_risk(self):
        # Already expired → whole qty is loss, tier 'expired'
        r = _compute_risk(10.0, 5.0, -1, 2.0)
        self.assertEqual(r['risk_tier'], 'expired')
        self.assertEqual(r['expected_unsold_qty'], 10.0)
        self.assertEqual(r['expected_loss'], 50.0)
        # Sells through in time → tier 'low', no loss
        r = _compute_risk(10.0, 5.0, 100, 1.0)          # 100 days × 1/day covers 10
        self.assertEqual(r['risk_tier'], 'low')
        self.assertEqual(r['expected_loss'], 0.0)
        # Mostly won't sell → 'critical'
        r = _compute_risk(100.0, 5.0, 10, 1.0)          # sells 10, 90 unsold → 90%
        self.assertEqual(r['risk_tier'], 'critical')
        self.assertEqual(r['expected_unsold_qty'], 90.0)
        self.assertEqual(r['expected_loss'], 450.0)
        # Partial → 'medium'
        r = _compute_risk(100.0, 5.0, 10, 7.0)          # sells 70, 30 unsold → 30%
        self.assertEqual(r['risk_tier'], 'medium')
        # Velocity unknown (engine not run) & not expired → blank
        self.assertIsNone(_compute_risk(10.0, 5.0, 30, None)['risk_tier'])
        # No qty → blank
        self.assertIsNone(_compute_risk(None, 5.0, 30, 2.0)['risk_tier'])

    def test_markdown_reco(self):
        # Normal: 20 days left → 25% band, well above margin floor
        r = _markdown_reco(100.0, 200.0, 20)
        self.assertEqual(r['markdown_discount_pct'], 25.0)
        self.assertEqual(r['markdown_net_price'], 150.0)
        # Margin floor clamps the discount (cost near price)
        r = _markdown_reco(180.0, 200.0, 20)
        self.assertLess(r['markdown_discount_pct'], 25.0)     # clamped below ladder
        self.assertGreaterEqual(r['markdown_net_price'], 180.0)   # never below cost
        # Expiry too far out → no markdown
        self.assertIsNone(_markdown_reco(100.0, 200.0, 200)['markdown_discount_pct'])
        # Already expired → no markdown
        self.assertIsNone(_markdown_reco(100.0, 200.0, -1)['markdown_discount_pct'])
        # Price barely above cost → can't discount without breaching floor
        self.assertIsNone(_markdown_reco(199.0, 200.0, 20)['markdown_discount_pct'])


# ── Supplier resolution (DB) ──────────────────────────────────────────────────

class SupplierScorecardTests(TestCase):
    """B2 — shelf-life-at-receipt aggregation per main supplier (pure PG)."""

    def _entry(self, code, sup, cat, doc, exp, item='X1'):
        PurchaseExpiryEntry.objects.create(
            branch_code='100', supplier_code=sup, supplier_name=f'Sup {sup}',
            supplier_category=cat, doc_number=code, doc_date=doc,
            item_code=item, item_name=item, dblitemflag=1, entered_expiry=exp,
            qty=Decimal('5'),
        )

    def setUp(self):
        # S1 (main): one short-dated (3mo) + one long (24mo) → 50% short
        self._entry('1', 'S1', 'OFFICIAL_DISTRIBUTOR', _dt.date(2026, 1, 1), _dt.date(2026, 4, 1), item='A')
        self._entry('2', 'S1', 'OFFICIAL_DISTRIBUTOR', _dt.date(2026, 1, 1), _dt.date(2028, 1, 1), item='B')
        # S9 (non-main) → excluded from the default (main-only) scorecard
        self._entry('3', 'S9', 'SMALL_WAREHOUSE', _dt.date(2026, 1, 1), _dt.date(2026, 3, 1), item='A')

    def test_scorecard_main_only_and_percentages(self):
        rows = supplier_scorecard(short_dated_months=6)
        by = {r['supplier_code']: r for r in rows}
        self.assertIn('S1', by)
        self.assertNotIn('S9', by)                    # non-main excluded
        self.assertEqual(by['S1']['lines'], 2)
        self.assertEqual(by['S1']['items'], 2)
        self.assertEqual(by['S1']['short_dated_lines'], 1)
        self.assertEqual(by['S1']['pct_short_dated'], 50.0)
        self.assertEqual(by['S1']['min_shelf_months'], 3.0)   # 90 days

    def test_scorecard_threshold_widens_short_dated(self):
        # With a 30-month threshold, BOTH lines count as short-dated.
        rows = supplier_scorecard(short_dated_months=30)
        by = {r['supplier_code']: r for r in rows}
        self.assertEqual(by['S1']['short_dated_lines'], 2)
        self.assertEqual(by['S1']['pct_short_dated'], 100.0)


class StockExpiryReportTests(TestCase):
    """Live near-expiry / expired mirror (StockExpiryBalance) report + summary."""

    def setUp(self):
        from apps.catalog.models import Item
        from apps.batches.models import StockExpiryBalance
        t = _dt.date.today()
        Item.objects.create(softech_id='X1', name='Item X1', cost_price=Decimal('10'),
                            pack_price=Decimal('15'))
        Item.objects.create(softech_id='X2', name='Item X2', cost_price=Decimal('200'),
                            pack_price=Decimal('260'), is_imported=True, requires_fridge=True)

        def e(**k):
            base = dict(branch_code='130', store_code='101', item_name='x', batch_no='',
                        is_quarantine=False)
            base.update(k)
            StockExpiryBalance.objects.create(**base)

        e(item_code='X1', expiry_date=t + _dt.timedelta(days=20),  qty=Decimal('5'))   # near
        e(item_code='X1', branch_code='140', expiry_date=t + _dt.timedelta(days=400), qty=Decimal('3'))  # far
        e(item_code='X2', expiry_date=t - _dt.timedelta(days=10),  qty=Decimal('2'))   # expired
        e(item_code='X3', store_code='102', is_quarantine=True,
          expiry_date=t + _dt.timedelta(days=5), qty=Decimal('100'))                   # quarantine

    def test_near_aggregates_in_window_only(self):
        by = {r['item_code']: r for r in stock_expiry_report(mode='near', within_days=180)}
        self.assertIn('X1', by)
        self.assertNotIn('X2', by)          # expired, not near
        self.assertNotIn('X3', by)          # quarantine excluded
        self.assertEqual(by['X1']['total_qty'], 5.0)     # only the in-window row
        self.assertEqual(by['X1']['value_at_risk'], 50.0)
        self.assertEqual(by['X1']['tier'], 'critical')

    def test_expired_mode(self):
        by = {r['item_code']: r for r in stock_expiry_report(mode='expired')}
        self.assertIn('X2', by)
        self.assertNotIn('X1', by)
        self.assertEqual(by['X2']['tier'], 'expired')
        self.assertEqual(by['X2']['value_at_risk'], 400.0)

    def test_quarantine_gate(self):
        self.assertNotIn('X3', {r['item_code'] for r in stock_expiry_report(mode='all')})
        self.assertIn('X3', {r['item_code'] for r in
                             stock_expiry_report(mode='all', include_quarantine=True)})

    def test_imported_filter(self):
        codes = {r['item_code'] for r in stock_expiry_report(mode='all', imported_only=True)}
        self.assertIn('X2', codes)
        self.assertNotIn('X1', codes)

    def test_summary_bands(self):
        s = stock_expiry_summary()
        self.assertEqual(s['lt_30']['items'], 1)      # X1
        self.assertEqual(s['expired']['items'], 1)    # X2

    def test_range_mode_filters_by_expiry(self):
        t = _dt.date.today()
        near = {r['item_code']: r for r in stock_expiry_report(
            mode='range', exp_from=t, exp_to=t + _dt.timedelta(days=30))}
        self.assertIn('X1', near)                       # today+20 batch matches
        self.assertNotIn('X2', near)                    # expired (past) — out of range
        self.assertEqual(near['X1']['total_qty'], 5.0)  # only the in-range batch, not the +400 one
        far = {r['item_code'] for r in stock_expiry_report(
            mode='range', exp_from=t + _dt.timedelta(days=300), exp_to=t + _dt.timedelta(days=500))}
        self.assertIn('X1', far)                         # the today+400 batch

    def test_store_filter(self):
        from apps.batches.models import StockExpiryBalance
        t = _dt.date.today()
        StockExpiryBalance.objects.create(
            branch_code='130', store_code='104', item_code='X9', item_name='x',
            batch_no='', expiry_date=t + _dt.timedelta(days=20), qty=Decimal('7'), is_quarantine=False)
        codes = {r['item_code'] for r in stock_expiry_report(mode='all', store_codes=['104'])}
        self.assertEqual(codes, {'X9'})


class MarkdownRevertReminderTests(TestCase):
    """A5.2 follow-on — flag stale, un-reverted near-expiry markdowns."""

    def _req(self, item, u, status_, executed_at, source='near_expiry', rolled_from=None):
        from apps.discount_approvals.models import ItemPriceChangeRequest
        return ItemPriceChangeRequest.objects.create(
            item=item, requested_by=u, old_values={}, new_values={'special_discp': '15'},
            reason='near-expiry', source=source, status=status_,
            erp_executed_at=executed_at, rolled_back_from=rolled_from)

    def test_only_stale_unreverted_flagged(self):
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from apps.catalog.models import Item
        u = get_user_model().objects.create_user(username='mru', password='x')
        old = timezone.now() - _dt.timedelta(days=120)
        now = timezone.now()

        i1 = Item.objects.create(softech_id='RV1', name='Rev1')
        self._req(i1, u, 'executed', old)                       # stale, unreverted → flagged
        i2 = Item.objects.create(softech_id='RV2', name='Rev2')
        self._req(i2, u, 'executed', now)                       # recent → not flagged
        i3 = Item.objects.create(softech_id='RV3', name='Rev3')
        r3 = self._req(i3, u, 'executed', old)                  # stale but rolled back → not flagged
        self._req(i3, u, 'executed', old, source='rollback', rolled_from=r3)

        self.assertEqual(remind_markdown_reversals(grace_days=90), 1)


class NearExpiryIncentiveSeedTests(TestCase):
    """A5.3 — seed a near-expiry staff incentive via the existing engine."""

    def test_seed_creates_inactive_program_and_rule(self):
        from django.core.management import call_command
        from apps.incentives.models import IncentiveProgram, IncentiveRule

        call_command('seed_near_expiry_incentive', days=90, percent=2.5, verbosity=0)
        prog = IncentiveProgram.objects.get(name='حافز تصريف قرب انتهاء الصلاحية')
        self.assertFalse(prog.is_active)                     # inactive by default (pays money)
        rule = IncentiveRule.objects.get(program=prog)
        self.assertEqual(rule.expiry_within_days, 90)
        self.assertEqual(float(rule.incentive_value), 2.5)
        self.assertEqual(rule.incentive_type, 'percent')

        # Idempotent — re-run adds no duplicates
        call_command('seed_near_expiry_incentive', days=90, percent=2.5, verbosity=0)
        self.assertEqual(IncentiveProgram.objects.filter(
            name='حافز تصريف قرب انتهاء الصلاحية').count(), 1)
        self.assertEqual(IncentiveRule.objects.filter(program=prog).count(), 1)

    def test_seed_activate_flag(self):
        from django.core.management import call_command
        from apps.incentives.models import IncentiveProgram
        call_command('seed_near_expiry_incentive', name='NE Active', activate=True, verbosity=0)
        self.assertTrue(IncentiveProgram.objects.get(name='NE Active').is_active)


class ShortDatedAndProneTests(TestCase):
    """C1 detect_short_dated + C2 expiry_prone_items (pure PG)."""

    def _e(self, code, sup='S1', cat='OFFICIAL_DISTRIBUTOR', doc='1', doc_date=None,
           exp=None, item='I1'):
        PurchaseExpiryEntry.objects.create(
            branch_code='100', supplier_code=sup, supplier_name=f'Sup {sup}',
            supplier_category=cat, doc_number=doc, doc_date=doc_date,
            item_code=item, item_name=f'Item {item}', dblitemflag=1,
            entered_expiry=exp, qty=Decimal('5'),
        )

    def test_detect_short_dated_recent_main_only(self):
        t = _dt.date.today()
        # recent main, ~2.3mo shelf → short-dated ✓
        self._e('R1', doc='1', doc_date=t - _dt.timedelta(days=10), exp=t + _dt.timedelta(days=60), item='SD1')
        # recent main, long shelf → not short
        self._e('R2', doc='2', doc_date=t - _dt.timedelta(days=10), exp=t + _dt.timedelta(days=400), item='LONG')
        # old purchase (outside recent window) though short → excluded
        self._e('R3', doc='3', doc_date=t - _dt.timedelta(days=100), exp=t - _dt.timedelta(days=40), item='OLD')
        # non-main short → excluded
        self._e('R4', sup='S9', cat='SMALL_WAREHOUSE', doc='4',
                doc_date=t - _dt.timedelta(days=10), exp=t + _dt.timedelta(days=60), item='NMN')

        found = detect_short_dated(since_dt=None)   # ignore synced_at for the test
        codes = {e['item_code'] for e in found}
        self.assertEqual(codes, {'SD1'})

    def test_expiry_prone_percentages_and_flag(self):
        t = _dt.date.today()
        # P1: 3 purchases, 2 short-dated → 66.7% → reorder_review
        self._e('A', doc='10', doc_date=t - _dt.timedelta(days=30), exp=t + _dt.timedelta(days=60), item='P1')
        self._e('B', doc='11', doc_date=t - _dt.timedelta(days=30), exp=t + _dt.timedelta(days=60), item='P1')
        self._e('C', doc='12', doc_date=t - _dt.timedelta(days=30), exp=t + _dt.timedelta(days=500), item='P1')
        # P2: 2 purchases, 0 short → 0%
        self._e('D', doc='13', doc_date=t - _dt.timedelta(days=30), exp=t + _dt.timedelta(days=500), item='P2')
        self._e('E', doc='14', doc_date=t - _dt.timedelta(days=30), exp=t + _dt.timedelta(days=500), item='P2')

        rows = {r['item_code']: r for r in expiry_prone_items(months_back=12, min_short_pct=30)}
        self.assertEqual(rows['P1']['lines'], 3)
        self.assertEqual(rows['P1']['short_dated_lines'], 2)
        self.assertEqual(rows['P1']['pct_short_dated'], 66.7)
        self.assertTrue(rows['P1']['reorder_review'])
        self.assertEqual(rows['P2']['pct_short_dated'], 0.0)
        self.assertFalse(rows['P2']['reorder_review'])


class BranchWorklistTests(TestCase):
    """D4 — weekly per-branch worklist notifies branch managers (audit mocked)."""

    def test_worklist_notifies_branch_managers(self):
        from apps.notifications.models import Notification
        from apps.batches import expiry_audit
        from .factories import make_branch, make_pharmacist

        b = make_branch(name='النزهة', softech_id='130')
        _, prof, _ = make_pharmacist('ph_worklist', branch=b)
        rows = [{
            'item_code': 'X1', 'item_name': 'Item X1', 'current_qty': 5,
            'earliest_entered_expiry': '2026-10-31',
            'value_at_risk': 100.0, 'expected_loss': 80.0,
        }]
        with patch.object(expiry_audit, 'audit_candidates', return_value=rows):
            summary = expiry_audit.generate_branch_worklists(notify=True)

        self.assertGreaterEqual(summary['branches_with_items'], 1)
        self.assertTrue(
            Notification.objects.filter(recipient=prof, notification_type='system',
                                        title__contains='قائمة صلاحيات الأسبوع').exists()
        )


class RebalanceSuggestTests(TestCase):
    """A4 — move near-expiry surplus from a slow branch to a fast one."""

    def setUp(self):
        from apps.branches.models import Branch
        from apps.catalog.models import Item
        self.b1 = Branch.objects.create(softech_branch_id='B01', name='Slow', name_ar='بطيء')
        self.b2 = Branch.objects.create(softech_branch_id='B02', name='Fast', name_ar='سريع')
        self.item = Item.objects.create(softech_id='Z1', name='Item Z1', cost_price=10)

    def test_surplus_moves_to_fast_branch(self):
        code = 'Z1'
        stock = {('B01', code): Decimal('100'), ('B02', code): Decimal('5')}
        # qty_90d: B01 sells nothing; B02 sells 900/90 = 10/day
        vel = {(code, 'B01'): 0.0, (code, 'B02'): 900.0}
        res = rebalance_suggest(code, 'B01', 30,
                                stock_fetcher=lambda bcs, ics: stock,
                                velocity_map=vel)
        self.assertEqual(res['from_branch'], 'B01')
        self.assertEqual(res['source_surplus'], 100.0)     # 100 − 0×30
        self.assertEqual(len(res['plan']), 1)
        self.assertEqual(res['plan'][0]['to_branch'], 'B02')
        self.assertEqual(res['plan'][0]['qty'], 100)       # min(100 surplus, 295 headroom)
        self.assertEqual(res['plan'][0]['to_branch_id'], self.b2.id)
        self.assertEqual(res['item_id'], self.item.id)

    def test_no_surplus_no_plan(self):
        code = 'Z1'
        stock = {('B01', code): Decimal('10'), ('B02', code): Decimal('5')}
        vel = {(code, 'B01'): 900.0, (code, 'B02'): 900.0}   # B01 sells 10/day → clears 10 easily
        res = rebalance_suggest(code, 'B01', 30,
                                stock_fetcher=lambda bcs, ics: stock, velocity_map=vel)
        self.assertEqual(res['source_surplus'], 0.0)
        self.assertEqual(res['plan'], [])


class ResolveMainSuppliersTests(TestCase):

    def setUp(self):
        SupplierSegmentation.objects.create(
            supplier_code='S1', supplier_name='Distributor One',
            supplier_category='OFFICIAL_DISTRIBUTOR')
        SupplierSegmentation.objects.create(
            supplier_code='S2', supplier_name='Pharma Maker',
            supplier_category='MANUFACTURER')
        SupplierSegmentation.objects.create(
            supplier_code='S3', supplier_name='Corner Warehouse',
            supplier_category='SMALL_WAREHOUSE')
        SupplierSegmentation.objects.create(
            supplier_code='S4', supplier_name='Mr Patient',
            supplier_category='PATIENT_REPURCHASE')

    def test_default_returns_only_main_categories(self):
        result = resolve_main_suppliers()
        self.assertEqual(set(result.keys()), {'S1', 'S2'})
        self.assertEqual(result['S1']['category'], 'OFFICIAL_DISTRIBUTOR')
        self.assertEqual(result['S2']['name'], 'Pharma Maker')

    def test_custom_categories(self):
        result = resolve_main_suppliers(categories=['SMALL_WAREHOUSE'])
        self.assertEqual(set(result.keys()), {'S3'})

    def test_empty_when_no_main_suppliers(self):
        SupplierSegmentation.objects.all().delete()
        self.assertEqual(resolve_main_suppliers(), {})


# ── audit_candidates (DB + injected stock fetcher) ────────────────────────────

class AuditCandidatesTests(TestCase):
    """
    The period is an ENTERED-EXPIRY window (batches a MAIN supplier logged as
    expiring in the window); the purchase itself may have happened at any time.
      A100 — main supplier, batch expiring in window, IN STOCK now  → candidate
      A200 — main supplier, expiring in window, NOT in stock          → excluded
      A300 — expiring in window + in stock, but NON-main supplier      → excluded
      A400 — main + in stock, but entered expiry OUTSIDE the window    → excluded
    """
    WINDOW_FROM = _dt.date(2026, 9, 1)     # ENTERED-EXPIRY window
    WINDOW_TO   = _dt.date(2026, 9, 30)

    def _entry(self, **kw):
        base = dict(
            branch_code='130', supplier_code='S1', supplier_name='Distributor One',
            supplier_category='OFFICIAL_DISTRIBUTOR', doc_number='1000',
            doc_date=_dt.date(2023, 6, 1),          # purchased long ago — must not matter
            item_code='A100', item_name='Item A100',
            dblitemflag=1, entered_expiry=_dt.date(2026, 9, 15), qty=Decimal('10'),
            store_code='100',
        )
        base.update(kw)
        return PurchaseExpiryEntry.objects.create(**base)

    def setUp(self):
        # A100 — candidate: TWO batches expiring in the window + one OUTSIDE it.
        self._entry(item_code='A100', dblitemflag=1, entered_expiry=_dt.date(2026, 9, 5))
        self._entry(item_code='A100', dblitemflag=2, doc_number='1001',
                    entered_expiry=_dt.date(2026, 9, 25))
        self._entry(item_code='A100', dblitemflag=3, doc_number='1010',
                    entered_expiry=_dt.date(2027, 3, 31))   # expiry OUTSIDE window
        # A200 — main + expiring in window but not in stock
        self._entry(item_code='A200', item_name='Item A200', doc_number='1002',
                    entered_expiry=_dt.date(2026, 9, 20))
        # A300 — expiring in window + in stock but NON-main supplier
        self._entry(item_code='A300', item_name='Item A300', doc_number='1003',
                    supplier_code='S9', supplier_name='Corner Warehouse',
                    supplier_category='SMALL_WAREHOUSE',
                    entered_expiry=_dt.date(2026, 9, 10))
        # A400 — main + in stock but entered expiry OUTSIDE the window
        self._entry(item_code='A400', item_name='Item A400', doc_number='1004',
                    doc_date=_dt.date(2022, 5, 1), entered_expiry=_dt.date(2025, 5, 31))

    def _stock(self, in_stock_codes):
        """Return a fake stock_fetcher that reports the given codes on-hand."""
        def fetcher(branch_codes, item_codes):
            out = {}
            for code in item_codes:
                if code in in_stock_codes:
                    out[('130', code)] = Decimal('7')
            return out
        return fetcher

    def test_only_in_stock_main_supplier_in_window(self):
        # Everything on-hand → discriminators left are "main supplier" +
        # "entered expiry inside the window".
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A100', 'A200', 'A300', 'A400'}),
        )
        codes = {r['item_code'] for r in rows}
        self.assertIn('A100', codes)      # main + expiring in window + in stock
        self.assertIn('A200', codes)
        self.assertNotIn('A300', codes)   # non-main supplier
        self.assertNotIn('A400', codes)   # expiry outside window

    def test_out_of_stock_excluded(self):
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A100'}),   # only A100 on-hand
        )
        codes = {r['item_code'] for r in rows}
        self.assertEqual(codes, {'A100'})
        self.assertNotIn('A200', codes)   # expiring in window but NOT in stock

    def test_candidate_aggregates_in_window_batches(self):
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A100'}),
        )
        a100 = next(r for r in rows if r['item_code'] == 'A100')
        # Only the two IN-WINDOW batches count; the 2027 one is excluded.
        self.assertEqual(a100['entry_count'], 2)
        self.assertEqual(a100['earliest_entered_expiry'], '2026-09-05')
        self.assertEqual(a100['latest_entered_expiry'], '2026-09-25')
        self.assertEqual(a100['current_qty'], 7.0)
        self.assertEqual(a100['branches_in_stock'], ['130'])
        self.assertEqual(a100['suppliers'], ['Distributor One'])

    def test_non_main_supplier_excluded_even_if_in_stock(self):
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A100', 'A300'}),
        )
        self.assertNotIn('A300', {r['item_code'] for r in rows})

    def test_window_excludes_out_of_period_expiry(self):
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A100', 'A400'}),
        )
        self.assertNotIn('A400', {r['item_code'] for r in rows})

    def test_purchase_date_does_not_matter(self):
        # A very old purchase (2021) with an IN-WINDOW expiry still qualifies —
        # the report keys on entered expiry, not purchase date.
        self._entry(item_code='A400', doc_number='1099', doc_date=_dt.date(2021, 1, 1),
                    item_name='Item A400', entered_expiry=_dt.date(2026, 9, 12))
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO,
            stock_fetcher=self._stock({'A400'}),
        )
        self.assertIn('A400', {r['item_code'] for r in rows})

    def test_only_in_stock_false_returns_all_triggers(self):
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO, only_in_stock=False,
        )
        codes = {r['item_code'] for r in rows}
        # All MAIN-supplier items expiring in window regardless of stock: A100, A200.
        self.assertEqual(codes, {'A100', 'A200'})
        for r in rows:
            self.assertIsNone(r['current_qty'])

    def test_has_entered_expiry_passed_flag(self):
        # A batch whose expiry is well in the past → flag True (deterministic:
        # 2020 < any run date). Use a matching past expiry window.
        self._entry(item_code='A500', item_name='Item A500', doc_number='1005',
                    entered_expiry=_dt.date(2020, 6, 30))
        rows = audit_candidates(
            _dt.date(2020, 1, 1), _dt.date(2020, 12, 31),
            stock_fetcher=self._stock({'A500'}),
        )
        a500 = next(r for r in rows if r['item_code'] == 'A500')
        self.assertTrue(a500['has_entered_expiry_passed'])

    def test_enrichment_and_sort_and_filters(self):
        # Two items with different economics (expiry within the window).
        Item.objects.create(softech_id='E1', name='Cheap Local',
                            cost_price=10, pack_price=15, is_imported=False)
        Item.objects.create(softech_id='E2', name='Expensive Imported',
                            cost_price=200, pack_price=260, is_imported=True,
                            requires_fridge=True, shape_name_ar='قطرة',
                            medicine_type_name_ar='عيون')
        for code in ('E1', 'E2'):
            self._entry(item_code=code, item_name='', doc_number=f'D{code}',
                        entered_expiry=_dt.date(2026, 9, 15))

        def stock(branch_codes, item_codes):
            qty = {'E1': Decimal('100'), 'E2': Decimal('10')}
            return {('130', c): qty[c] for c in item_codes if c in qty}

        rows = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO,
                                stock_fetcher=stock, sort='value_at_risk')
        by = {r['item_code']: r for r in rows if r['item_code'] in ('E1', 'E2')}
        # Enrichment: value_at_risk = qty × unit_cost
        self.assertEqual(by['E1']['value_at_risk'], 1000.0)   # 100 × 10
        self.assertEqual(by['E2']['value_at_risk'], 2000.0)   # 10 × 200
        self.assertEqual(by['E2']['unit_cost'], 200.0)
        self.assertTrue(by['E2']['is_imported'])
        self.assertFalse(by['E1']['is_imported'])
        self.assertEqual(by['E2']['item_name'], 'Expensive Imported')  # name from catalog
        # New filterable attributes
        self.assertTrue(by['E2']['is_fridge'])
        self.assertFalse(by['E1']['is_fridge'])
        self.assertEqual(by['E2']['shape'], 'قطرة')
        self.assertEqual(by['E2']['medicine_type'], 'عيون')

        # Sort by value_at_risk → E2 (2000) before E1 (1000).
        order = [r['item_code'] for r in rows if r['item_code'] in ('E1', 'E2')]
        self.assertEqual(order, ['E2', 'E1'])

        # Sort by qty → E1 (100) before E2 (10).
        rows_q = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO,
                                  stock_fetcher=stock, sort='qty')
        order_q = [r['item_code'] for r in rows_q if r['item_code'] in ('E1', 'E2')]
        self.assertEqual(order_q, ['E1', 'E2'])

        # imported_only keeps just E2.
        rows_imp = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO,
                                    stock_fetcher=stock, imported_only=True)
        self.assertNotIn('E1', {r['item_code'] for r in rows_imp})
        self.assertIn('E2', {r['item_code'] for r in rows_imp})

        # min_value_at_risk drops E1 (1000 < 1500).
        rows_var = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO,
                                    stock_fetcher=stock, min_value_at_risk=1500)
        codes_var = {r['item_code'] for r in rows_var}
        self.assertIn('E2', codes_var)
        self.assertNotIn('E1', codes_var)

    def test_stock_age_fifo_and_sort(self):
        # AGE1: 50 on hand = big old batch (Sep-2025) + small recent top-up
        #       (Aug-2026) → oldest on-hand unit is STILL from Sep-2025.
        # AGE2: 8 on hand, only a recent Aug-2026 arrival → fresh.
        for code in ('AGE1', 'AGE2'):
            self._entry(item_code=code, item_name=f'Item {code}', doc_number=f'AG{code}',
                        entered_expiry=_dt.date(2026, 9, 15))

        def stock(bcs, codes):
            q = {'AGE1': Decimal('50'), 'AGE2': Decimal('8')}
            return {('130', c): q[c] for c in codes if c in q}

        def arrivals(bcs, codes):
            data = {
                ('130', 'AGE1'): [(_dt.date(2026, 8, 1), Decimal('10')),
                                  (_dt.date(2025, 9, 1), Decimal('100'))],
                ('130', 'AGE2'): [(_dt.date(2026, 8, 1), Decimal('10'))],
            }
            return {k: v for k, v in data.items() if k[1] in codes}

        rows = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO,
                                stock_fetcher=stock, arrivals_fetcher=arrivals,
                                sort='stock_age')
        by = {r['item_code']: r for r in rows if r['item_code'] in ('AGE1', 'AGE2')}
        self.assertEqual(by['AGE1']['oldest_arrival_date'], '2025-09-01')
        self.assertEqual(by['AGE2']['oldest_arrival_date'], '2026-08-01')
        self.assertEqual(by['AGE1']['stock_age_days'],
                         (_dt.date.today() - _dt.date(2025, 9, 1)).days)
        self.assertEqual(by['AGE1']['oldest_arrival_branch'], '130')
        # Longest-sitting first
        order = [r['item_code'] for r in rows if r['item_code'] in ('AGE1', 'AGE2')]
        self.assertEqual(order, ['AGE1', 'AGE2'])

    def test_stock_age_absent_when_not_in_stock(self):
        rows = audit_candidates(self.WINDOW_FROM, self.WINDOW_TO, only_in_stock=False)
        for r in rows:
            self.assertIsNone(r['stock_age_days'])

    def test_branch_scope_filters_stock_not_mirror(self):
        # A100's purchase-expiry entries are all at br130 (setUp), mimicking
        # central HQ purchasing. The item is physically IN STOCK at br160.
        # Auditing br160 must still surface it — the expiry trigger is chain-wide;
        # branch_codes only scopes CURRENT STOCK.
        def stock160(bcs, codes):   # respects requested scope, like _current_stock
            return {('160', c): Decimal('5') for c in codes if c == 'A100' and '160' in bcs}
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO, branch_codes=['160'],
            stock_fetcher=stock160, with_stock_age=False,
        )
        a100 = [r for r in rows if r['item_code'] == 'A100']
        self.assertEqual(len(a100), 1)
        self.assertEqual(a100[0]['branches_in_stock'], ['160'])
        # entry_count reflects the chain-wide in-window entries (2), not br160's.
        self.assertEqual(a100[0]['entry_count'], 2)

    def test_branch_scope_excludes_when_not_in_stock_there(self):
        # In stock only at br130; auditing br160 → not present.
        def stock130(bcs, codes):
            return {('130', c): Decimal('5') for c in codes if c == 'A100' and '130' in bcs}
        rows = audit_candidates(
            self.WINDOW_FROM, self.WINDOW_TO, branch_codes=['160'],
            stock_fetcher=stock130, with_stock_age=False,
        )
        self.assertNotIn('A100', {r['item_code'] for r in rows})


class NodeConnectionTests(TestCase):
    """_node_conn must pass Branch.effective_db_port (a property) as a value, not call it —
    calling it failed every branch node with "'int' object is not callable"."""

    def test_branch_node_gets_int_port(self):
        from apps.batches.stock_expiry import _node_conn
        from apps.branches.models import Branch
        b = Branch.objects.create(softech_branch_id='B77', name='Node', name_ar='فرع',
                                  db_host=' 10.0.0.7 ', db_port=5001)
        with patch('config.sybase.get_branch_connection') as gbc:
            _node_conn(b)
        gbc.assert_called_once_with('10.0.0.7', 5001, b.db_name or 'SOFTECHDB9')

    def test_hq_without_host_uses_central(self):
        from apps.batches.stock_expiry import _node_conn
        from apps.branches.models import Branch
        b = Branch.objects.create(softech_branch_id='B78', name='HQ', name_ar='الرئيسي', db_host='', kind=Branch.KIND_HQ)
        with patch('config.sybase.get_sybase_connection') as central, \
             patch('config.sybase.get_branch_connection') as gbc:
            _node_conn(b)
        central.assert_called_once_with()
        gbc.assert_not_called()

    def test_branch_without_host_never_reads_hq(self):
        # B01 (2026-11): a branch with no address was read from the HQ server and its stock counted twice.
        from apps.batches.stock_expiry import _node_conn
        from apps.branches.models import Branch
        b = Branch.objects.create(softech_branch_id='B79', name='New', name_ar='جديد', db_host=' ')
        with patch('config.sybase.get_sybase_connection') as central, \
             patch('config.sybase.get_branch_connection') as gbc:
            with self.assertRaises(ValueError):
                _node_conn(b)
        central.assert_not_called()
        gbc.assert_not_called()

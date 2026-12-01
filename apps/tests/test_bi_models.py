"""
apps/tests/test_bi_models.py

Owner BI (apps/bi) — line catalogue seed and the actuals data models.
"""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.bi.models import ActualMonth, BiLine, OfficialFigure
from apps.tests.factories import make_branch

IS_CODES = ['net_sales', 'cost_of_sales', 'gross_profit', 'other_revenue', 'interest_income', 'capital_gains',
            'general_expenses', 'selling_expenses', 'depreciation', 'operating_expenses',
            'financing_expenses', 'unclassified', 'income_tax', 'net_profit']
BS_CODES = ['cash', 'inventory', 'receivables', 'other_current_assets', 'fixed_assets_net', 'other_assets',
            'payables', 'short_term_debt', 'long_term_debt', 'other_liabilities', 'equity']
DRIVERS = ['branch_count', 'sales_per_branch_month']


class BiLineSeedTests(TestCase):

    def test_lines_seeded(self):
        codes = set(BiLine.objects.values_list('code', flat=True))
        self.assertEqual(codes, set(IS_CODES + BS_CODES + DRIVERS))
        orders = list(BiLine.objects.values_list('order', flat=True))
        self.assertEqual(len(orders), len(set(orders)))
        self.assertEqual(list(BiLine.objects.filter(kind='is').order_by('order').values_list('code', flat=True)),
                         IS_CODES)

    def test_totals_flagged_exactly(self):
        totals = set(BiLine.objects.filter(is_total=True).values_list('code', flat=True))
        self.assertEqual(totals, {'gross_profit', 'net_profit'})   # R4b: operating_expenses is a line

    def test_labels_and_sides(self):
        self.assertEqual(BiLine.objects.get(code='interest_income').label_ar, 'فوائد')
        self.assertEqual(BiLine.objects.get(code='income_tax').label_ar, 'ضريبة دخل')
        self.assertEqual(BiLine.objects.get(code='cash').bs_side, 'asset')
        self.assertEqual(BiLine.objects.get(code='payables').bs_side, 'liability')
        self.assertEqual(BiLine.objects.get(code='equity').bs_side, 'equity')
        self.assertEqual(BiLine.objects.get(code='net_sales').bs_side, '')


class BiConstraintTests(TestCase):

    def test_official_unique_per_year_period_line(self):
        line = BiLine.objects.get(code='net_sales')
        OfficialFigure.objects.create(year=2025, period='FY', line=line, amount=Decimal('10.00'))
        OfficialFigure.objects.create(year=2025, period='H1', line=line, amount=Decimal('5.00'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            OfficialFigure.objects.create(year=2025, period='FY', line=line, amount=Decimal('11.00'))

    def test_actualmonth_unique_key(self):
        line = BiLine.objects.get(code='net_sales')
        br = make_branch('فرع أ', 'B01')
        kw = dict(year=2025, month=3, line=line, amount=Decimal('1.00'), source='softech')
        ActualMonth.objects.create(branch=br, **kw)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ActualMonth.objects.create(branch=br, **kw)
        # company-level (branch NULL): Postgres ignores NULLs in a plain unique, so a partial constraint
        ActualMonth.objects.create(branch=None, **kw)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ActualMonth.objects.create(branch=None, **kw)
        # a different source for the same key is fine
        ActualMonth.objects.create(branch=None, **{**kw, 'source': 'gl'})

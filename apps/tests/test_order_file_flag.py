"""
apps/tests/test_order_file_flag.py

«في ملفات الشراء» (docs/superpowers/specs/2026-12-04-order-file-flag-design.md): every item-level /supply export
says whether the item is already requested (positive gap) on a pivot or Croston order file downloaded in the last
N days. This module covers recording Croston downloads and the lookup helper. Nothing reads or writes SOFTECH.
"""
import datetime as dt
import json

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.tests.factories import make_admin, make_item

TODAY = timezone.localdate()


def day(n):
    return TODAY + dt.timedelta(days=n)


def at(n):
    return timezone.make_aware(dt.datetime.combine(day(n), dt.time(10, 0)))


def _snap(lines, n=-1, sheet='pivot'):
    from apps.purchasing.models import PivotSheetSnapshot
    s = PivotSheetSnapshot.objects.create(
        source='download', sheet=sheet, line_count=len(lines),
        lines=[{'item_code': c, 'total_gap': q, 'supplier_code': ''} for c, q in lines])
    PivotSheetSnapshot.objects.filter(pk=s.pk).update(exported_at=at(n))
    return s


def _setting(key, value):
    from apps.config.models import SystemSetting
    SystemSetting.objects.update_or_create(key=key, defaults={'label': key, 'value': json.dumps(value),
                                                             'value_type': 'json'})


NOT_FOUND = 'غير موجود — يحتاج طلب منفصل'


class LookupTests(TestCase):

    def _cells(self, code, **kw):
        from apps.purchasing import order_file_flag as f
        return f.cells(f.lookup([code], **kw).get(code))

    def test_pivot_within_window_flagged(self):
        _snap([('CAT', 40)], n=-3)
        text, d = self._cells('CAT')
        self.assertEqual(text, f'مطلوب — بيفوت {day(-3):%d/%m} (40)')
        self.assertEqual(d, day(-3))

    def test_outside_window_not_flagged(self):
        _snap([('CAT', 40)], n=-9)
        self.assertEqual(self._cells('CAT', days=7), [NOT_FOUND, None])

    def test_croston_counts(self):
        _snap([('CAT', 25)], n=-1, sheet='croston')
        text, d = self._cells('CAT')
        self.assertEqual(text, f'مطلوب — كروستون {day(-1):%d/%m} (25)')
        self.assertEqual(d, day(-1))

    def test_fractional_qty_one_decimal(self):
        _snap([('CAT', 2.54)], n=-1)
        self.assertTrue(self._cells('CAT')[0].endswith('(2.5)'))

    def test_newest_file_wins(self):
        _snap([('CAT', 10)], n=-5, sheet='pivot')
        _snap([('CAT', 30)], n=-2, sheet='croston')
        text, d = self._cells('CAT')
        self.assertEqual(text, f'مطلوب — كروستون {day(-2):%d/%m} (30)')
        self.assertEqual(d, day(-2))

    def test_window_edge_inclusive(self):
        _snap([('CAT', 5)], n=-7)
        self.assertEqual(self._cells('CAT', days=7)[1], day(-7))
        self.assertEqual(self._cells('CAT', days=6), [NOT_FOUND, None])

    def test_one_query_for_many_codes(self):
        from apps.purchasing import order_file_flag as f
        _snap([(f'C{i}', 1) for i in range(500)], n=-1)

        def count(codes):
            with CaptureQueriesContext(connection) as ctx:
                f.lookup(codes)
            return len(ctx)

        one = count(['C1'])
        many = count([f'C{i}' for i in range(500)])
        self.assertEqual(one, many)
        self.assertLessEqual(many, 2)      # the setting + the snapshots

    def test_setting_changes_window_and_header(self):
        from apps.purchasing import order_file_flag as f
        _setting('order_file_flag_days', 3)
        _snap([('CAT', 5)], n=-5)
        self.assertEqual(f.flag_days(), 3)
        self.assertEqual(f.headers(), ['في ملفات الشراء (آخر 3 يوم)', 'تاريخ آخر ملف'])
        self.assertEqual(f.lookup(['CAT']), {})

    def test_default_and_minimum(self):
        from apps.purchasing import order_file_flag as f
        self.assertEqual(f.flag_days(), 7)
        _setting('order_file_flag_days', 0)
        self.assertEqual(f.flag_days(), 1)

    def test_order_flags_wrapper(self):
        from apps.purchasing.order_file_flag import OrderFlags, NOTE
        _snap([('CAT', 4)], n=-1)
        of = OrderFlags(['CAT', 'ZZZ'])
        self.assertEqual(of.headers[1], 'تاريخ آخر ملف')
        self.assertEqual(of.cells('CAT')[1], day(-1))
        self.assertEqual(of.cells('ZZZ'), [NOT_FOUND, None])
        self.assertEqual(of.note, NOTE(7))
        self.assertIn('في ملفات الشراء: هل الصنف مطلوب', of.note)


class FlagPolishTests(TestCase):

    def test_setting_seeded(self):
        from apps.config.management.commands.seed_config import DEFAULT_SETTINGS
        row = next(d for d in DEFAULT_SETTINGS if d.get('key') == 'order_file_flag_days')
        self.assertEqual((row['value'], row['value_type']), ('7', 'integer'))

    def test_qty_rounds_without_trailing_zero(self):
        from apps.purchasing.order_file_flag import _qty
        self.assertEqual([_qty(3), _qty(2.5), _qty(2.96), _qty(0.04)], ['3', '2.5', '3', '0'])

    def test_lookup_normalises_stored_code(self):
        from apps.purchasing import order_file_flag as f
        from apps.purchasing.models import PivotSheetSnapshot
        s = PivotSheetSnapshot.objects.create(
            source='download', sheet='pivot', line_count=2,
            lines=[{'item_code': 123, 'total_gap': 2}, {'item_code': ' 456 ', 'total_gap': 3}])
        PivotSheetSnapshot.objects.filter(pk=s.pk).update(exported_at=at(-1))
        found = f.lookup(['123', '456'])
        self.assertEqual(set(found), {'123', '456'})
        self.assertEqual(found['456']['qty'], 3.0)


class RecordingTests(TestCase):

    def setUp(self):
        from apps.branches.models import Branch
        from apps.purchasing.models import DemandCalculationRun, ItemDemandAggregated, ItemDemandMetrics
        self.run = DemandCalculationRun.objects.create(status='success')
        br = Branch.objects.create(softech_branch_id='130', name='ElNozha', is_active=True)
        self.need = make_item('NEED', 'C1')
        it = self.need
        ItemDemandMetrics.objects.create(run=self.run, item=it, branch=br, calc_date=TODAY, monthly_avg=10,
                                         current_stock=0, gap=4)
        ItemDemandAggregated.objects.create(run=self.run, item=it, calc_date=TODAY, total_monthly_avg=10,
                                            total_current_stock=0, total_gap=4, abc_class='A')
        _u, _s, self.client_ = make_admin('ofl_admin')

    def test_advanced_pivot_export_records_croston(self):
        from apps.purchasing.models import PivotSheetSnapshot
        r = self.client_.get('/api/purchasing/advanced-pivot-export/')
        self.assertEqual(r.status_code, 200)
        snap = PivotSheetSnapshot.objects.get()
        self.assertEqual(snap.sheet, 'croston')
        self.assertEqual([l['item_code'] for l in snap.lines], ['C1'])
        self.assertGreater(snap.lines[0]['total_gap'], 0)
        self.assertTrue(snap.file_name)
        r = self.client_.get('/api/purchasing/advanced-pivot-export/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(PivotSheetSnapshot.objects.count(), 1)

    def test_export_still_200_when_record_snapshot_raises(self):
        from unittest import mock
        with mock.patch('apps.purchasing.views._pivot_sheets.record_snapshot', side_effect=RuntimeError('boom')):
            r = self.client_.get('/api/purchasing/advanced-pivot-export/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type'])
        self.assertTrue(r.content)

    def test_same_lines_pivot_and_croston_both_stored(self):
        from apps.purchasing.models import PivotSheetSnapshot
        from apps.purchasing.pivot_sheets import record_snapshot
        lines = [{'item_code': 'A', 'total_gap': 2.0, 'supplier_code': ''}]
        self.assertIsNotNone(record_snapshot(lines, staff=None, run=None, params={}))
        self.assertIsNotNone(record_snapshot(lines, staff=None, run=None, params={}, sheet='croston'))
        self.assertIsNone(record_snapshot(lines, staff=None, run=None, params={}, sheet='croston'))
        self.assertEqual(PivotSheetSnapshot.objects.count(), 2)

    def test_receipt_check_ignores_croston(self):
        from apps.procurement import receipt_check
        _snap([('CAT', 4)], n=-1, sheet='croston')
        self.assertEqual(receipt_check._sheets(day(-5)), [])
        _snap([('CAT', 4)], n=-1, sheet='pivot')
        self.assertEqual(len(receipt_check._sheets(day(-5))), 1)
        # the "first sheet" bound used by the check also skips Croston
        self.assertEqual(receipt_check._check_lines(TODAY)[1], day(-1))

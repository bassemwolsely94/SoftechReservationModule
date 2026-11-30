"""
/supply «تلبية طلبات الفروع» — ISR fulfilment plan (apps/purchasing/isr_fulfillment.py):
the deterministic plan (ceiling, whole-pack excess, donor cascade → HQ → shortage), the
formula workbook, and the read-only API (access, validation, snapshot reuse, export).
SOFTECH is never touched here: collect() is replaced by a fixed snapshot.
"""
import io
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, SimpleTestCase, override_settings
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.purchasing import isr_fulfillment as F
from apps.purchasing.network_plan import plan_network
from apps.tests.factories import make_hq

User = get_user_model()


def _snap():
    """ISR 261609 from branch 160; donors 130/140/150; HQ = '100'.
       A: 10 req. 160 has 2 @ rate 4 (max 6 → 12 after = over). 150 has 20 @ rate 2 (max 3,
          excess 17) → gives all 10.
       B: 15 req. 130 has 5, no sales (max 0, excess 5); 140 has 3.6 @ rate 1 (max 1.5,
          excess 2 whole packs); HQ 4.7 → 4 whole packs; shortage 4.
       C: 3 req, nothing anywhere → shortage 3."""
    return {
        'isr_numbers': ['261609'],
        'isrs': [{'isr': '261609', 'branch': '160', 'for_branch': '100', 'date': '2026-10-01',
                  'approved': 1, 'value': 200.0, 'user': '11', 'lines': [
                      {'code': 'A', 'qty': 10.0, 'nowqty_at_request': 2, 'cost': 5.0, 'price': 7},
                      {'code': 'B', 'qty': 15.0, 'nowqty_at_request': 0, 'cost': 10.0, 'price': 12},
                      {'code': 'C', 'qty': 3.0, 'nowqty_at_request': 0, 'cost': 2.0, 'price': 3},
                  ]}],
        'branches': ['130', '140', '150', '160'],
        'branch_names': {'160': 'فرع 160'},
        'stock': {'160': {'A': 2.0}, '150': {'A': 20.0}, '130': {'B': 5.0}, '140': {'B': 3.6},
                  '100': {'B': 4.7}},
        'eng': {'A|160': [4.0, 4.0], 'A|150': [2.0, -17.0], 'B|140': [1.0, -1.0]},
        'names': {'A': 'ITEM A', 'B': 'ITEM B', 'C': 'ITEM C'},
        'down': [], 'run_id': 81, 'taken_at': '2026-10-02T10:00:00',
    }



# SimpleTestCase classes below must not reach the database. Branch / user labels come
# from apps.finance.recon_labels, whose 10-minute cache was only warm by luck (filled by
# an earlier DB test); pin it empty so labels fall back to the bare code.
_NO_LABELS = mock.patch('apps.finance.recon_labels._maps',
                        new=lambda: {'at': 0.0, 'branches': {}, 'users': {}})

NEED_T = 'الاحتياج (حتى التغطية المستهدفة)'     # every branch's need header on a request sheet (C5)


def _group_cols(ws, label):
    """{header: column} of one branch group on a request sheet (row 4 group, row 5 headers)."""
    start = next(c for c in range(1, ws.max_column + 1) if ws.cell(4, c).value == label)
    end = start
    while end + 1 <= ws.max_column and ws.cell(4, end + 1).value is None:
        end += 1
    return {ws.cell(5, c).value: c for c in range(start, end + 1)}

class CeilingAndParseTests(SimpleTestCase):
    def test_branch_column_order(self):
        self.assertEqual(F.branch_column_order(['150', '130', '170', '140', '160']),
                         ['130', '140', '150', '160', '170'])
        self.assertEqual(F.branch_column_order(['200', '130', 'CC']), ['130', '200', 'CC'])
        # code order (owner 2026-10-05), new-value safe: HQ 100 first, a new 230 after 170
        self.assertEqual(F.branch_column_order(['230', '170', '150', '100', '160', '130', '140']),
                         ['100', '130', '140', '150', '160', '170', '230'])

    def test_ceiling_matches_workbook_formula(self):
        self.assertEqual(F.ceiling(0.9, 1.5), 1.4)       # 1.35 → 1.4 half-up (no float drift)
        self.assertEqual(F.ceiling(0.3, 1.5), 1.0)       # 0.45 → never below one pack
        self.assertEqual(F.ceiling(0, 1.5), 0.0)         # no sales → no ceiling
        self.assertEqual(F.ceiling(12.38, 1.5), 18.6)

    def test_parse_numbers(self):
        self.assertEqual(F.parse_isr_numbers('261609, 2615043 ،261609'), ['261609', '2615043'])
        self.assertEqual(F.parse_isr_numbers(['261609', 2615043]), ['261609', '2615043'])
        for bad in ('', '26A1', '1; DROP TABLE x', '12345678901'):
            with self.assertRaises(ValueError):
                F.parse_isr_numbers(bad)
        with self.assertRaises(ValueError):
            F.parse_isr_numbers(' '.join(str(i) for i in range(F.MAX_ISRS + 1)))


@_NO_LABELS
class ComputeTests(TestCase):   # the workbook reads «بيانات الصنف» live
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()

    def test_plan_cascade_hq_and_shortage(self):
        p = F.compute(_snap(), 1.5)
        r = p['isrs'][0]
        self.assertEqual(r['donors'], ['150', '130', '140'])         # most excess first
        a, b, c = r['lines']
        self.assertEqual((a['from_branches'], a['from_hq'], a['shortage']), (10, 0, 0))
        self.assertTrue(a['req']['over_ceiling'])
        self.assertEqual(a['req']['ceiling'], 6.0)
        self.assertEqual({d['branch']: d['give'] for d in b['donors']}, {'150': 0, '130': 5, '140': 2})
        self.assertEqual((b['from_branches'], b['from_hq'], b['shortage']), (7, 4, 4))
        self.assertEqual((c['from_branches'], c['from_hq'], c['shortage']), (0, 0, 3))
        self.assertIsNone(c['req']['stock'])                         # no stkbal row → blank
        t = r['totals']
        self.assertEqual((t['requested'], t['from_branches'], t['from_hq'], t['shortage']), (28, 17, 4, 7))
        self.assertEqual((t['full_branches'], t['full_all'], t['over_ceiling']), (1, 1, 1))
        self.assertEqual((t['value_branches'], t['value_shortage']), (120.0, 46.0))
        self.assertEqual(r['from_by_donor'], {'150': 10, '130': 5, '140': 2})
        self.assertEqual(r['user_name'], '')                           # snapshot carries no name
        self.assertEqual(p['totals']['shortage'], 7)

    def test_hq_fills_alone_when_it_covers_the_whole_request(self):
        """Owner rule 2026-10-04: HQ enough → one shipment from HQ, no branch transfer."""
        s = _snap()
        s['stock']['100'] = {'A': 10.0, 'B': 4.7}                     # A: HQ 10 ≥ 10 requested
        a, b, _ = F.compute(s, 1.5)['isrs'][0]['lines']
        self.assertEqual((a['hq_first'], a['from_hq'], a['from_branches'], a['shortage']), (True, 10, 0, 0))
        self.assertTrue(all(d['give'] == 0 for d in a['donors']))      # branch 150 keeps its excess
        self.assertEqual((b['hq_first'], b['from_branches'], b['from_hq']), (False, 7, 4))   # HQ short → cascade
        s['stock']['100']['A'] = 9.9                                    # 9 whole packs < 10 → cascade
        a = F.compute(s, 1.5)['isrs'][0]['lines'][0]
        self.assertEqual((a['hq_first'], a['from_branches'], a['from_hq']), (False, 10, 0))
        ws = F.build_workbook(s, 1.5)['ISR 261609']
        heads = [ws.cell(5, c).value for c in range(1, ws.max_column + 1)]
        self.assertIn('الرئيسي يغطي الطلب؟', heads)
        self.assertFalse([h for h in heads if str(h).startswith('من فرع')])   # per-donor detail lives in «تجميعي»
        hf = heads.index('الرئيسي يغطي الطلب؟') + 1
        self.assertTrue(str(ws.cell(6, hf).value).startswith('=IF('))

    def test_higher_coverage_donors_keep_more(self):
        b = F.compute(_snap(), 3)['isrs'][0]['lines'][1]
        self.assertEqual((b['from_branches'], b['from_hq'], b['shortage']), (5, 4, 6))   # 140 keeps 3
        a = F.compute(_snap(), 3)['isrs'][0]['lines'][0]
        self.assertFalse(a['req']['over_ceiling'])                   # 12 after vs max 12


@_NO_LABELS
class WorkbookTests(TestCase):   # the workbook reads «بيانات الصنف» live
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()

    def test_every_built_formula_survives_neutralising(self):
        # R5: the exports save through neutralise_formulas(wb, keep_safe_formulas=True)
        from core.export_safety import is_safe_formula
        wb = F.build_workbook(_snap(), 2)
        formulas = [c.value for ws in wb.worksheets for row in ws.iter_rows() for c in row
                    if c.data_type == 'f']
        self.assertTrue(formulas)
        self.assertEqual([f for f in formulas if not is_safe_formula(f)], [])

    def test_sheets_coverage_cell_and_formulas(self):
        wb = F.build_workbook(_snap(), 2)
        self.assertEqual(wb.sheetnames, ['ملخص', F.COMPILED_TITLE, 'ISR 261609', 'الشرح'])
        self.assertEqual(wb['ملخص']['C4'].value, 2.0)
        ws = wb['ISR 261609']
        groups = [ws.cell(4, c).value for c in range(1, ws.max_column + 1) if ws.cell(4, c).value]
        at = lambda code: next(i for i, g in enumerate(groups) if str(g).startswith(f'فرع {code}'))  # «فرع 150 · name»
        # owner 2026-10-05: the requesting branch first, then the others by code 130 → 140 → 150
        self.assertTrue(str(groups[1]).startswith('الفرع الطالب 160'))
        self.assertLess(at('130'), at('140'))
        self.assertLess(at('140'), at('150'))
        # the donor draw order lives in «تجميعي» now; the ISR sheet says where its plan comes from
        self.assertIn(F.COMPILED_TITLE, ws.cell(2, 1).value)
        formulas = [ws.cell(6, c).value for c in range(1, ws.max_column + 1)]
        self.assertTrue(any(isinstance(v, str) and F.COV_REF in v for v in formulas))
        self.assertTrue(wb.calculation.fullCalcOnLoad)
        self.assertEqual(F.workbook_filename(_snap()), 'isr_fulfillment_261609_2026-10-02.xlsx')


def _user(username, *, role='salesperson', group=None):
    from apps.users.models import ERPUser, StaffProfile
    u = User.objects.create_user(username=username, password='x')
    StaffProfile.objects.create(user=u, role=role)
    if group is not None:
        ERPUser.objects.create(username=username, user_group=str(group), is_active=True)
    return u


@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class FulfilmentApiTests(TestCase):
    URL = '/api/purchasing/isr/fulfilment/'

    def setUp(self):
        make_hq('100', self)   # HQ is read through hq_code()
        cache.clear()
        self.c = APIClient()

    def test_needs_supply_access(self):
        self.c.force_authenticate(_user('1399', group=14))            # صيدلي group
        self.assertEqual(self.c.post(self.URL, {'isrs': '261609'}, format='json').status_code, 403)

    def test_bad_input(self):
        self.c.force_authenticate(_user('18', group=19))
        self.assertEqual(self.c.post(self.URL, {'isrs': 'abc'}, format='json').status_code, 400)
        self.assertEqual(self.c.post(self.URL, {'isrs': '261609', 'coverage': 50},
                                     format='json').status_code, 400)

    def test_missing_isr_is_404(self):
        self.c.force_authenticate(_user('18', group=19))
        with mock.patch.object(F, 'collect', side_effect=F.IsrNotFound(['999'])):
            r = self.c.post(self.URL, {'isrs': '999'}, format='json')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.data['missing'], ['999'])

    def test_plan_then_replan_reuses_snapshot_then_export(self):
        self.c.force_authenticate(_user('18', group=19))
        with mock.patch.object(F, 'collect', return_value=_snap()) as col:
            r1 = self.c.post(self.URL, {'isrs': '261609', 'coverage': 1.5, 'basis': 'requested'},
                             format='json')
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.data['totals']['shortage'], 7)
            tok = r1.data['token']
            r2 = self.c.post(self.URL, {'isrs': '261609', 'coverage': 3, 'token': tok, 'basis': 'requested'},
                             format='json')
            self.assertEqual(r2.data['totals']['shortage'], 9)       # B 6 + C 3
            self.assertEqual(col.call_count, 1)                      # no second SOFTECH read
            self.c.post(self.URL, {'isrs': '261609', 'token': tok, 'refresh': True}, format='json')
            self.assertEqual(col.call_count, 2)                      # explicit refresh re-reads
            ex = self.c.post(self.URL + 'export/', {'isrs': '261609', 'coverage': 2,
                                                    'token': r2.data['token']}, format='json')
        self.assertEqual(ex.status_code, 200)
        self.assertIn('spreadsheetml', ex['Content-Type'])
        self.assertIn('isr_fulfillment_261609', ex['Content-Disposition'])
        wb = load_workbook(io.BytesIO(ex.content))
        self.assertEqual(wb['ملخص']['C4'].value, 2)


def _fake_items_plan(node, items):
    """build_items_plan without SOFTECH / catalog: one line per (code, qty)."""
    return [{'itemcode': c, 'item_name': c, 'itemqty': int(qty), 'itemqty_cfarma': float(qty),
             'nowqty': 0.0, 'itemsaleprice': 1.0, 'itemcostprice': 2.0, 'suppcode': '', 'gap': float(qty)}
            for c, qty in items]


@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class DonorReturnTests(TestCase):
    """«from branches» → one donor→HQ proposal per donor, tagged with the branch's ISR;
    never a second HQ→branch ISR; never twice for the same (ISR, donor)."""

    def setUp(self):
        make_hq('100', self)   # HQ is read through hq_code()
        cache.clear()
        p = mock.patch('apps.purchasing.isr_writer.build_items_plan', side_effect=_fake_items_plan)
        p.start()
        self.addCleanup(p.stop)

    def test_one_branch_to_hq_proposal_per_donor(self):
        from apps.purchasing.models import IsrPush
        res = F.create_donor_returns(_snap(), 1.5)
        self.assertEqual([(c['donor'], c['qty']) for c in res['created']], [('150', 10), ('130', 5), ('140', 2)])
        ps = IsrPush.objects.order_by('id')
        self.assertEqual(ps.count(), 3)                                   # no HQ→branch leg
        for p in ps:
            self.assertEqual((p.kind, p.dest_branchcode, p.status, p.origin_isr),
                             (IsrPush.KIND_BRANCH_TO_HQ, '100', IsrPush.STATUS_PROPOSED, 261609))
            self.assertIn('261609', p.notes)
        self.assertEqual(ps.get(branchcode='150').lines_snapshot[0]['itemcode'], 'A')

    def test_second_call_skips_live_and_cancel_frees(self):
        from apps.purchasing.models import IsrPush
        F.create_donor_returns(_snap(), 1.5)
        again = F.create_donor_returns(_snap(), 1.5)
        self.assertEqual(again['created'], [])
        self.assertEqual({s['donor'] for s in again['skipped']}, {'150', '130', '140'})
        IsrPush.objects.filter(branchcode='130').update(status=IsrPush.STATUS_CANCELLED)
        third = F.create_donor_returns(_snap(), 1.5)
        self.assertEqual([c['donor'] for c in third['created']], ['130'])

    def test_db_constraint_blocks_parallel_duplicate(self):
        from django.db import IntegrityError, transaction
        from apps.purchasing.models import IsrPush
        IsrPush.objects.create(branchcode='150', dest_branchcode='100', kind='branch_to_hq', origin_isr=261609)
        with self.assertRaises(IntegrityError), transaction.atomic():
            IsrPush.objects.create(branchcode='150', dest_branchcode='100', kind='branch_to_hq', origin_isr=261609)

    def test_api_needs_supply_write_and_reads_fresh(self):
        c = APIClient()
        c.force_authenticate(_user('ph1', role='pharmacist'))         # may view, may not create
        url = '/api/purchasing/isr/fulfilment/proposals/'
        self.assertEqual(c.post(url, {'isrs': '261609'}, format='json').status_code, 403)
        c.force_authenticate(_user('18', group=19))
        with mock.patch.object(F, 'collect', return_value=_snap()) as col:
            r = c.post(url, {'isrs': '261609', 'coverage': 1.5, 'isr': '261609', 'token': 'old',
                             'basis': 'requested'}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(col.call_count, 1)                           # never a cached snapshot
        self.assertTrue(r.data['plan']['isrs'][0]['user'])
        self.assertEqual(len(r.data['created']), 3)
        self.assertEqual(len(r.data['plan']['returns']['261609']), 3)
        self.assertEqual(c.post(url, {'isrs': '261609', 'isr': '777'}, format='json').status_code, 400)


def _conn(rows):
    cur = mock.MagicMock()
    cur.fetchall.return_value = rows
    conn = mock.MagicMock()
    conn.cursor.return_value = cur
    return conn


@_NO_LABELS
class UnreachableBranchFallbackTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """A branch server that is down (e.g. 170, JZ006 timeout on 2026-10-04) must not
    leave its stock blank: use server 100's copy, and say so in Arabic."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def _run(self, hq_copy):
        from types import SimpleNamespace as NS
        b130, b170 = NS(softech_branch_id='130'), NS(softech_branch_id='170')

        def node(b, target):
            if b.softech_branch_id == '170':
                raise RuntimeError('java.sql.SQLException: JZ006: Caught IOException')
            return _conn([('A', 2.0)])
        with mock.patch('apps.purchasing.rate_writer._read_conn_for_target', side_effect=node), \
                mock.patch('apps.purchasing.rate_writer.resolve_store', return_value='x'), \
                mock.patch('config.sybase.get_sybase_connection', return_value=_conn([('A', 9.0)])), \
                mock.patch.object(F, '_hq_copy_stock', **hq_copy), \
                self.assertLogs('apps.purchasing.isr_fulfillment', level='WARNING'):
            return F._live_stock([b130, b170], ['A'])

    def test_down_branch_uses_hq_copy_and_says_so(self):
        stock, down, fb = self._run({'return_value': ({'170': {'A': 4.0}}, {'170': '2026-10-03 08:19'})})
        self.assertEqual(stock, {'130': {'A': 2.0}, '100': {'A': 9.0}, '170': {'A': 4.0}})
        self.assertEqual((down, fb), ([], {'170': '2026-10-03 08:19'}))
        note = F.fallback_notes(fb)[0]
        self.assertIn('170', note)
        self.assertIn('2026-10-03 08:19', note)
        self.assertNotIn('JZ006', note)                                  # no raw Java errors

    def test_copy_also_failing_is_reported_in_arabic(self):
        stock, down, fb = self._run({'side_effect': RuntimeError('server 100 down')})
        self.assertNotIn('170', stock)
        self.assertEqual(fb, {})
        self.assertIn('سيرفر فرع 170', down[0])

    def test_copy_time_is_last_synced_branch_transaction(self):
        """'as of' = newest stktransm of that branch on server 100 — NOT stkbal.trans_time
        (a row stamp: 170's rows said 08:19 yesterday while its sales had synced to 00:38)."""
        import datetime as dt
        from types import SimpleNamespace as NS
        conn = _conn([('A', 4.0)])
        conn.cursor.return_value.fetchone.return_value = (dt.datetime(2026, 10, 4, 0, 38, 49),)
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn), \
                mock.patch('apps.purchasing.rate_writer.resolve_store', return_value='170'):
            stock, as_of = F._hq_copy_stock([NS(softech_branch_id='170')], ['A'])
        self.assertEqual((stock, as_of), ({'170': {'A': 4.0}}, {'170': '2026-10-04 00:38'}))
        sqls = [c.args[0] for c in conn.cursor.return_value.execute.call_args_list]
        self.assertTrue(any('FROM stktransm' in s for s in sqls))
        self.assertFalse(any('trans_time FROM stkbal' in s for s in sqls))

    def test_plan_flags_requester_from_copy(self):
        s = _snap()
        s['fallback'] = {'160': '2026-10-03 08:17'}
        p = F.compute(s, 1.5)
        self.assertTrue(p['isrs'][0]['requester_from_hq_copy'])
        self.assertEqual(p['isrs'][0]['requester_copy_at'], '2026-10-03 08:17')
        self.assertIn('160', p['notices'][0])
        wb = F.build_workbook(s, 1.5)
        notes = [c.value for c in wb['الشرح']['A'] if c.value]
        self.assertTrue(any('آخر نسخة متزامنة' in v for v in notes))
        ws = wb['ISR 261609']
        self.assertIn('2026-10-03 08:17', ws['A3'].value)                # warning on the ISR sheet
        self.assertIn('الفرع الطالب 160 (نسخة الرئيسي)',
                      [ws.cell(4, c).value for c in range(1, ws.max_column + 1)])


class BuildItemsPlanStockTests(TestCase):
    """Regression: build_items_plan referenced an undefined _READ_CHUNK, so the source
    node's stock read always failed and every transfer / توزيعة leg recorded nowqty 0."""

    def test_reads_source_node_stock(self):
        from apps.branches.models import Branch
        from apps.catalog.models import Item
        from apps.purchasing import isr_writer
        Branch.objects.create(name='B150', softech_branch_id='150')
        Item.objects.create(softech_id='A', name='ITEM A', pack_price=10, cost_price=5)
        cur = mock.MagicMock()
        cur.fetchall.return_value = [('A', 7.0)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        with mock.patch('config.sybase.get_branch_connection', return_value=conn), \
                self.assertNoLogs('apps.purchasing.isr_writer', level='WARNING'):
            lines = isr_writer.build_items_plan('150', [('A', 3)])
        self.assertEqual((lines[0]['itemqty'], lines[0]['nowqty']), (3, 7.0))


class RecentPickerTests(TestCase):
    def test_recent_list_marks_ours_and_names_user(self):
        import datetime as dt
        from apps.purchasing.models import IsrPush
        from apps.users.models import ERPUser
        # synced SOFTECH users: username = usercode, user_id = SOFTECH userid (the name)
        ERPUser.objects.create(username='11', user_id='Store Keeper', full_name='', user_group='19')
        IsrPush.objects.create(branchcode='170', dest_branchcode='170', isrdocnumber=2617031)
        cur = mock.MagicMock()
        cur.fetchall.return_value = [
            (261609.0, '160', '100', dt.datetime(2026, 10, 2), 1, 36567.589, '11', 45, 345.0),
            (2617031.0, '170', '170', dt.datetime(2026, 9, 29), 1, 27120.7, '1509', 72, 267.0)]
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        with mock.patch('config.sybase.get_sybase_connection', return_value=conn):
            rows = F.recent_branch_isrs(500)                           # clamped to 90 days
        sql = cur.execute.call_args[0][0]
        self.assertIn('-90', sql)
        self.assertIn("branchcode <> '100'", sql)                      # varchar column
        self.assertEqual(rows[0], {'isr': '261609', 'branch': '160', 'for_branch': '100', 'date': '2026-10-02',
                                   'approved': True, 'value': 36567.589, 'user': '11',
                                   'user_name': 'Store Keeper', 'lines': 45, 'qty': 345.0, 'ours': False})
        self.assertTrue(rows[1]['ours'])
        self.assertEqual(rows[1]['user_name'], '')                     # unknown code → code only
        self.assertEqual(F.user_label('11', {'11': 'Store Keeper'}), '11 · Store Keeper')
        self.assertEqual(F.user_label('1509', {}), '1509')

    def test_isr_list_shows_code_and_softech_name(self):
        from apps.purchasing.models import IsrPush
        from apps.users.models import ERPUser
        ERPUser.objects.create(username='1509', user_id='BASSEM', user_group='10')
        u = _user('1509', role='admin')
        IsrPush.objects.create(branchcode='130', dest_branchcode='130', created_by=u)
        c = APIClient()
        c.force_authenticate(u)
        r = c.get('/api/purchasing/isr/pushes/')
        self.assertEqual(r.data['results'][0]['created_by'], '1509 · BASSEM')

    @override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
    def test_recent_api_access_and_outage(self):
        c = APIClient()
        url = '/api/purchasing/isr/fulfilment/recent/'
        c.force_authenticate(_user('1399', group=14))
        self.assertEqual(c.get(url).status_code, 403)
        c.force_authenticate(_user('18', group=19))
        with mock.patch.object(F, 'recent_branch_isrs', side_effect=RuntimeError('JZ006')), \
                self.assertLogs('apps.purchasing.isr_views', level='WARNING'):
            self.assertEqual(c.get(url).status_code, 503)
        with mock.patch.object(F, 'recent_branch_isrs', return_value=[]):
            r = c.get(url, {'days': 7})
        self.assertEqual((r.status_code, r.data['days']), (200, 7))


@_NO_LABELS
class FillCoverageTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """Owner 2026-10-05: a separate, deterministic fill coverage for the REQUESTING branch —
    show requested + recommended, ship per the chosen basis (default: the smaller)."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def test_recommended_qty_rule(self):
        self.assertEqual(F.recommended_qty(4.0, 2.0, 10.0, 1.5), 4.0)     # ceil(6 − 2)
        self.assertEqual(F.recommended_qty(4.0, 2.0, 1.0, 3.0), 10.0)     # may exceed the request
        self.assertEqual(F.recommended_qty(4.0, 9.0, 10.0, 1.5), 0.0)     # already above target
        self.assertEqual(F.recommended_qty(0.9, 0.3, 5.0, 1.5), 2.0)      # 1.35 − 0.3 = 1.05 → up → 2
        # owner 2026-10-24: no sales at the requester → the network's rate, else a seed — never
        # more than requested (was: ship the requested qty as is)
        self.assertEqual(F.recommended_qty(0, 0, 7.0, 1.5), 2.0)                       # seed: 2 packs
        self.assertEqual(F.recommended_qty(0, 0, 7.0, 1.5, price=450), 1.0)            # dear (≥ 300) → 1
        self.assertEqual(F.recommended_qty(0, 1, 7.0, 1.5), 1.0)                       # seed − stock
        self.assertEqual(F.recommended_qty(0, 3, 7.0, 1.5), 0.0)                       # already has the seed
        self.assertEqual(F.recommended_qty(0, 0, 7.0, 1.5, network=2.0), 3.0)          # 1.5 × 2
        self.assertEqual(F.recommended_qty(0, 0, 2.0, 1.5, network=5.0), 2.0)          # capped at requested
        self.assertEqual(F.recommended_qty(0, 1, 7.0, 1.5, network=0.4), 0.0)          # 0.6 − 1 < 0
        self.assertEqual(F.seed_qty(299.99), 2.0)
        self.assertEqual(F.seed_qty(300), 1.0)
        self.assertEqual((F.no_sales_basis(1.2, 3), F.no_sales_basis(0, 3), F.no_sales_basis(0, 0)),
                         (None, 'network', 'seed'))

    def test_basis_and_plan(self):
        r = F.compute(_snap(), 1.5, 1.5, 'min')['isrs'][0]
        a, b, c = r['lines']
        self.assertEqual((a['qty'], a['recommended'], a['plan_qty']), (10.0, 4.0, 4.0))
        self.assertEqual((a['from_branches'], a['shortage']), (4, 0.0))     # 150 gives 4, not 10
        # B: no sales at 160; network = (130: 0 + 140: 1 + 150: 0) / 3 → 1.5 × ⅓ = 0.5 → 1 pack
        self.assertEqual((b['no_sales'], b['no_sales_basis'], b['review']), (True, 'network', True))
        self.assertEqual((b['recommended'], b['plan_qty']), (1.0, 1.0))
        self.assertEqual(b['network_rate'], 0.33)                            # shown rounded
        # C: nobody sells it → seed 2 packs (price 3 < 300), under the 3 requested
        self.assertEqual((c['no_sales_basis'], c['recommended'], c['plan_qty']), ('seed', 2.0, 2.0))
        self.assertEqual((a['no_sales_basis'], a['review']), (None, False))
        self.assertEqual(r['totals']['requested'], 28.0)
        self.assertEqual((r['totals']['recommended'], r['totals']['planned']), (7.0, 7.0))
        # stated where it is applied (owner 2026-10-24): counts + the rule in words
        t = r['totals']
        self.assertEqual((t['no_sales_network'], t['no_sales_seed'], t['no_sales_asked'], t['no_sales_planned']),
                         (1, 1, 18.0, 3.0))
        plan = F.compute(_snap(), 1.5, 1.5, 'min')
        self.assertIn('عبوة واحدة إذا كان سعر الجمهور 300', plan['no_sales_rule'])
        self.assertEqual(plan['totals']['no_sales_seed'], 1)
        with mock.patch('apps.finance.recon_labels.branch_name', return_value=''):
            wb = F.build_workbook(_snap(), 1.5, 1.5, 'min')
        self.assertIn('كمية بدء', wb['ملخص']['A8'].value)
        self.assertIn('كمية بدء', ' '.join(str(c.value) for c in wb['الشرح']['A']))
        req = F.compute(_snap(), 1.5, 1.5, 'requested')['isrs'][0]['lines'][0]
        self.assertEqual((req['plan_qty'], req['from_branches']), (10.0, 10))   # the original plan
        rec = F.compute(_snap(), 1.5, 3.0, 'recommended')['isrs'][0]['lines'][0]
        self.assertEqual((rec['recommended'], rec['plan_qty']), (10.0, 10.0))  # 4 × 3 − 2
        self.assertEqual(F.compute(_snap(), 1.5)['isrs'][0]['lines'][0]['plan_qty'], 10.0)  # fn default

    def test_donor_coverage_is_independent(self):
        p = F.compute(_snap(), 1.5, 1.5, 'min')
        q = F.compute(_snap(), 1.5, 2.5, 'min')
        donor = lambda plan: plan['isrs'][0]['lines'][0]['donors']
        self.assertEqual(donor(p)[0]['ceiling'], donor(q)[0]['ceiling'])    # 150 keeps the same
        self.assertEqual(q['isrs'][0]['lines'][0]['recommended'], 8.0)      # 4 × 2.5 − 2

    def test_settings_validation(self):
        self.assertEqual(F.plan_settings({}), {'months': 1.0, 'fill': 1.5, 'basis': 'min'})   # donors 1 month
        self.assertEqual(F.plan_settings({'coverage': 2, 'fill_coverage': '1', 'basis': 'recommended'}),
                         {'months': 2.0, 'fill': 1.0, 'basis': 'recommended'})
        for bad in ({'fill_coverage': 0.1}, {'coverage': 20}, {'basis': 'all'}, {'fill_coverage': 'x'}):
            with self.assertRaises(ValueError):
                F.plan_settings(bad)

    def test_workbook_has_the_three_inputs_and_plan_columns(self):
        wb = F.build_workbook(_snap(), 1.5, 2.0, 'min')
        s = wb['ملخص']
        self.assertEqual((s['C4'].value, s['C5'].value, s['C6'].value), (1.5, 2.0, 'الأقل من الاثنين'))
        self.assertTrue(any('C6' in str(dv.sqref) for dv in s.data_validations.dataValidation))
        ws = wb['ISR 261609']
        heads = [c.value for c in ws[ws.max_row - 3] if c.value] + \
                [ws.cell(r, c).value for r in range(1, 6) for c in range(1, 25)]   # + «بيانات الصنف»
        self.assertIn('الكمية الموصى بها (تغطية الطلب)', heads)
        self.assertIn(F.plan_label_formula(), heads)          # header follows C6
        formulas = ' '.join(str(c.value) for row in ws.iter_rows() for c in row if isinstance(c.value, str))
        self.assertIn(F.FILL_REF, formulas)
        self.assertIn(F.BASIS_REF, formulas)


@_NO_LABELS
class CoverageNeedTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """Owner 2026-10-05: «الاحتياج» follows the coverage settings (requester: fill coverage,
    donors: donor coverage) — never the engine's own gap, never negative."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def test_rule(self):
        # owner's rule: months × rate − stock − in transit; positive → rounded UP (≥ 1 pack), else 0
        self.assertEqual(F.coverage_need(5.17, 0, 0.8), 5.0)       # 4.136 → 5
        self.assertEqual(F.coverage_need(0.92, 0, 1.0), 1.0)       # 0.92 → 1
        self.assertEqual(F.coverage_need(0.28, 0, 0.8), 1.0)       # slow mover, positive 0.224 → 1 pack
        self.assertEqual(F.coverage_need(0.28, 0.5, 0.8), 0.0)     # 0.224 − 0.5 < 0 → 0 (pack only if positive)
        self.assertEqual(F.coverage_need(16.7, 4, 0.8), 10.0)      # 13.36 − 4 = 9.36 → 10
        self.assertEqual(F.coverage_need(5, 4, 0.8), 0.0)          # exactly 0 → 0
        self.assertEqual(F.coverage_need(2.0, 20, 1.0), 0.0)       # well above → 0, not negative
        self.assertEqual(F.coverage_need(0, 3, 1.0), 0.0)          # doesn't sell → no need

    def test_plan_uses_settings_not_engine_gap(self):
        snap = _snap()
        snap['eng']['A|150'] = [2.0, -17.0]                         # engine says −17 (above its target)
        line = F.compute(snap, 1.0, 0.8, 'min')['isrs'][0]['lines'][0]
        d150 = next(d for d in line['donors'] if d['branch'] == '150')
        self.assertEqual(d150['need'], 0.0)                         # 20 on hand ≥ 2 × 1 month
        self.assertEqual(line['req']['need'], 2.0)                  # 160: 0.8 × 4 − 2 = 1.2 → up → 2
        self.assertGreaterEqual(min(d['need'] for d in line['donors']), 0)

    def test_workbook_need_columns_are_formulas(self):
        ws = F.build_workbook(_snap(), 1.0, 0.8, 'min')['ISR 261609']
        heads = {}
        for c in range(1, ws.max_column + 1):
            heads.setdefault(ws.cell(5, c).value, c)                 # the requester's (first) column
        self.assertIn(NEED_T, heads)
        self.assertNotIn('احتياج المحرك', heads)
        f = ws.cell(6, heads[NEED_T]).value
        self.assertTrue(f.startswith('=MAX(0,ROUNDUP(') and F.FILL_REF in f)


@_NO_LABELS
class InTransitTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """Owner 2026-10-05: count what is already on the way (doccode-125 transfers not yet
    received, issued within the engine's window — 14 days) so we never buy / move it twice."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def _snap(self, transit):
        s = _snap()
        s['transit'] = transit
        return s

    def test_requester_transit_lowers_recommended_and_need(self):
        base = F.compute(_snap(), 1.0, 1.5, 'min')['isrs'][0]['lines'][0]          # A @160
        self.assertEqual((base['recommended'], base['req']['need']), (4.0, 4.0))  # ceil(6 − 2)
        line = F.compute(self._snap({'160': {'A': 3.0}}), 1.0, 1.5, 'min')['isrs'][0]['lines'][0]
        self.assertEqual(line['req']['transit'], 3.0)
        self.assertEqual((line['recommended'], line['req']['need'], line['plan_qty']), (1.0, 1.0, 1.0))
        self.assertEqual(line['req']['after'], 2.0 + 3.0 + 1.0)                   # stock + transit + supplied
        self.assertEqual(line['shortage'] + line['from_branches'] + line['from_hq'], 1.0)

    def test_donor_transit_counts_for_its_need_but_never_moves(self):
        line = F.compute(self._snap({'150': {'A': 5.0}}), 1.0, 1.5, 'requested')['isrs'][0]['lines'][0]
        d150 = next(d for d in line['donors'] if d['branch'] == '150')
        self.assertEqual(d150['transit'], 5.0)
        self.assertEqual(d150['excess'], 18)                                       # 20 on shelf − 2, transit excluded
        self.assertEqual(line['network']['transit'], 5.0)

    def test_old_snapshot_without_transit_still_works(self):
        s = _snap()
        s.pop('transit', None)
        self.assertEqual(F.compute(s, 1.0, 1.5, 'min')['isrs'][0]['lines'][0]['req']['transit'], 0.0)

    def test_workbook_columns_and_formulas(self):
        ws = F.build_workbook(self._snap({'160': {'A': 3.0}}), 1.0, 1.5, 'min')['ISR 261609']
        heads = {}
        for c in range(1, ws.max_column + 1):
            heads.setdefault(ws.cell(5, c).value, c)                 # the requester's (first) column
        self.assertEqual(ws.cell(6, heads['بالطريق (لم يُستلم)']).value, 3.0)
        from openpyxl.utils import get_column_letter as L
        need = ws.cell(6, heads[NEED_T]).value
        self.assertIn(f'-{L(heads["بالطريق (لم يُستلم)"])}6', need)               # need nets transit
        rec = ws.cell(6, heads['الكمية الموصى بها (تغطية الطلب)']).value
        self.assertIn(f'{L(heads[NEED_T])}6', rec)                              # recommended = need
        self.assertIn('بالطريق للفروع', heads)


class InTransitWindowTests(TestCase):
    """The shared definition (apps/purchasing/in_transit.py): status in_transit, receiving
    branch known, issued within the window; summed per receiving branch."""

    def test_window_and_mapping(self):
        import datetime
        from django.utils import timezone
        from apps.branches.models import Branch
        from apps.purchasing.in_transit import by_branch_code
        from apps.transits.models import InTransitTransfer
        b160 = Branch.objects.create(softech_branch_id='160', name='Ramsis')
        b130 = Branch.objects.create(softech_branch_id='130', name='Nozha')
        today = timezone.localdate()
        mk = lambda doc, to, days, status='in_transit', items=None: InTransitTransfer.objects.create(
            erp_doc_number=doc, erp_supplying_branch_code='150', receiving_branch=to,
            issue_date=today - datetime.timedelta(days=days), transit_status=status,
            items_snapshot=items or [{'itemcode': 'A', 'qty': 2}])
        mk('1', b160, 1)
        mk('2', b160, 13, items=[{'itemcode': 'A', 'qty': 3}, {'itemcode': 'B', 'qty': 1}])
        mk('3', b160, 20)                                  # older than 14 days → stale, ignored
        mk('4', b130, 2, status='received')                # received → not in transit
        mk('5', b130, 2, items=[{'itemcode': 'Z', 'qty': 9}])  # item not asked for
        data, days = by_branch_code(['A', 'B'], max_age=14)
        self.assertEqual(days, 14)
        self.assertEqual(data, {'160': {'A': 5.0, 'B': 1.0}})
        self.assertEqual(by_branch_code(['A'], max_age=0)[0]['160']['A'], 7.0)   # 0 = no age limit


@_NO_LABELS
class RequesterCeilingTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """Owner 2026-10-05: the requesting branch's maximum uses ITS coverage (C5), and
    «يتجاوز الحد الأقصى؟» only when something is supplied and stock + transit + supplied > max."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def test_max_uses_fill_coverage(self):
        a = F.compute(_snap(), 1.5, 0.8, 'min')['isrs'][0]['lines'][0]          # A @160, rate 4
        self.assertEqual(a['req']['ceiling'], 3.2)                              # 4 × 0.8, not 4 × 1.5

    def test_flag_only_when_supplied(self):
        s = _snap()
        s['stock']['160']['A'] = 9.0                                            # already above max
        a = F.compute(s, 1.5, 0.8, 'min')['isrs'][0]['lines'][0]
        self.assertEqual(a['plan_qty'], 0.0)
        self.assertFalse(a['req']['over_ceiling'])                              # existing overstock ≠ flag
        r = F.compute(s, 1.5, 0.8, 'requested')['isrs'][0]['lines'][0]
        self.assertTrue(r['req']['over_ceiling'])                               # 9 + 10 supplied > 3.2

    def test_workbook(self):
        ws = F.build_workbook(_snap(), 1.5, 0.8, 'min')['ISR 261609']
        heads = [ws.cell(5, c).value for c in range(1, ws.max_column + 1)]
        rc = heads.index('الحد الأقصى') + 1                                      # the requester's (first)
        self.assertIn(F.FILL_REF, ws.cell(6, rc).value)
        rx = heads.index('يتجاوز الحد الأقصى؟') + 1
        from openpyxl.utils import get_column_letter as L
        pl = L(heads.index(F.plan_label_formula()) + 1)                        # the supplied qty
        self.assertTrue(ws.cell(6, rx).value.startswith(f'=IF(AND({pl}6>0,'))


def _multi_snap():
    """Three requests: 160 twice (2616021: X 6 + Y 2; 2616022: X 4), 130 once (2613010: X 5).
       X: 160 has 1 @ rate 4 (cover 0.25 → served first); 130 has 6 @ rate 2 (cover 3; it
          REQUESTS X, so it never donates); donors 150 (9 @ rate 2 → max 2, excess 7) and
          140 (3, no sales → excess 3) = pool 10; HQ 2.5 → 2 whole packs."""
    return {
        'isr_numbers': ['2616021', '2616022', '2613010'],
        'isrs': [
            {'isr': '2616021', 'branch': '160', 'for_branch': '100', 'date': '2026-10-01', 'approved': 1,
             'value': 70.0, 'user': '11', 'lines': [{'code': 'X', 'qty': 6.0, 'cost': 10.0},
                                                    {'code': 'Y', 'qty': 2.0, 'cost': 5.0}]},
            {'isr': '2616022', 'branch': '160', 'for_branch': '100', 'date': '2026-10-03', 'approved': 1,
             'value': 44.0, 'user': '11', 'lines': [{'code': 'X', 'qty': 4.0, 'cost': 11.0}]},
            {'isr': '2613010', 'branch': '130', 'for_branch': '100', 'date': '2026-10-02', 'approved': 1,
             'value': 50.0, 'user': '12', 'lines': [{'code': 'X', 'qty': 5.0, 'cost': 10.0}]},
        ],
        'branches': ['160', '130', '150', '140', '170'],
        'branch_names': {},
        'stock': {'160': {'X': 1.0}, '130': {'X': 6.0}, '150': {'X': 9.0}, '140': {'X': 3.0},
                  '100': {'X': 2.5}},
        'eng': {'X|160': [4.0, 0.0], 'X|130': [2.0, 0.0], 'X|150': [2.0, 0.0]},
        'names': {'X': 'ITEM X', 'Y': 'ITEM Y'},
        'down': [], 'run_id': 90, 'taken_at': '2026-10-18T10:00:00',
    }


@_NO_LABELS
class CompiledTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """«تجميعي» (owner 2026-10-18): every item once, same-branch requests merged (need counted
    once), shared pool served lowest-coverage first, requesters never donate the item."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)   # HQ is read through hq_code()


    def test_shared_pool_priority_and_merge(self):
        p = plan_network(_multi_snap(), 1, 1.5, 'requested')
        x = p['items'][0]
        self.assertEqual(x['code'], 'X')                                  # repeated items first
        self.assertEqual(x['requesters'], ['160', '130'])                 # lowest cover first
        self.assertEqual(x['isrs'], ['2616021', '2616022', '2613010'])
        r160, r130 = x['rows']['160'], x['rows']['130']
        self.assertEqual((r160['requested'], r160['plan'], r160['priority']), (10.0, 10.0, 1))
        self.assertEqual((r160['from_branches'], r160['from_hq'], r160['shortage']), (10.0, 0.0, 0.0))
        self.assertEqual((r130['from_branches'], r130['from_hq'], r130['shortage']), (0.0, 2.0, 3.0))
        self.assertEqual(r130['excess'], 0)                               # a requester never donates
        self.assertNotIn('130', x['donors'])
        self.assertEqual(x['pool'], 10)
        self.assertEqual({b: x['rows'][b]['give_requesters'] for b in x['donors']}, {'150': 7, '140': 3})
        self.assertEqual(x['excluded'], ['170'])                           # 170 unread: no longer a 0-give donor
        self.assertEqual((x['from_branches'], x['from_hq'], x['shortage']), (10.0, 2.0, 3.0))
        self.assertTrue(x['contested'])
        self.assertEqual(x['cost'], 11.0)                                 # latest request's cost
        self.assertEqual(p['items'][1]['n_branches'], 1)
        self.assertEqual(p['totals']['shared'], 1)

    def test_need_counted_once_for_a_branch_with_two_requests(self):
        x = plan_network(_multi_snap(), 1, 1.5, 'min')['items'][0]
        # 160: need = 1.5 × 4 − 1 = 5 → plan min(10, 5) = 5 (not 5 per request)
        self.assertEqual((x['rows']['160']['recommended'], x['rows']['160']['plan']), (5.0, 5.0))

    def test_hq_fills_a_requester_alone_when_what_is_left_covers_it(self):
        s = _multi_snap()
        s['stock']['100']['X'] = 12.0
        x = plan_network(s, 1, 1.5, 'requested')['items'][0]
        self.assertEqual((x['rows']['160']['from_hq'], x['rows']['160']['from_branches']), (10.0, 0.0))
        # 2 left at HQ < 5 → 130 draws on the pool first, then HQ
        self.assertEqual((x['rows']['130']['from_branches'], x['rows']['130']['from_hq']), (5.0, 0.0))

    def test_compiled_sheet_layout_and_formulas(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        self.assertEqual(wb.sheetnames[:2], ['ملخص', F.COMPILED_TITLE])
        ws = wb[F.COMPILED_TITLE]
        groups = [str(ws.cell(4, c).value) for c in range(1, ws.max_column + 1) if ws.cell(4, c).value]
        order = [g.split()[1] for g in groups if g.startswith('فرع ')]
        self.assertEqual(order, ['130', '140', '150', '160', '170'])
        heads = [ws.cell(5, c).value for c in range(1, ws.max_column + 1)]
        self.assertEqual(ws.cell(6, 1).value, 'X')
        self.assertEqual(ws.cell(6, heads.index('عدد الفروع الطالبة') + 1).value, 2)
        self.assertEqual(ws.cell(6, 1).fill.fgColor.rgb[-6:], 'FCE4D6')        # repeated item tinted
        self.assertNotEqual(ws.cell(7, 1).fill.fgColor.rgb[-6:], 'FCE4D6')
        row6 = [ws.cell(6, c).value for c in range(1, ws.max_column + 1)]
        self.assertTrue(any(isinstance(v, str) and F.FILL_REF in v for v in row6))
        self.assertTrue(any(isinstance(v, str) and F.COV_REF in v for v in row6))
        # the summary carries the de-duplicated totals
        summary_text = [wb['ملخص'].cell(r, 1).value for r in range(1, 40)]
        self.assertTrue(any(isinstance(t, str) and 'بعد التجميع' in t for t in summary_text))

    def test_isr_sheet_plan_cells_reference_compiled(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        ws = wb['ISR 2616021']
        heads = {ws.cell(5, c).value: c for c in range(1, ws.max_column + 1)}
        for h in (F.plan_label_formula(), 'إجمالي من الفروع', 'من الرئيسي', 'نقص (شراء)'):
            for row in (6, 7):
                v = ws.cell(row, heads[h]).value
                self.assertTrue(isinstance(v, str) and v.startswith('=') and f"'{F.COMPILED_TITLE}'!" in v, (h, row, v))

    def test_isr_sheet_has_no_per_donor_columns(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        for title in ('ISR 2616021', 'ISR 2616022', 'ISR 2613010'):
            ws = wb[title]
            heads = [str(ws.cell(5, c).value) for c in range(1, ws.max_column + 1)]
            self.assertEqual([h for h in heads if h.startswith('من فرع')], [], title)

    def test_summary_has_network_buy_line(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        s = wb['ملخص']
        rows = {s.cell(r, 1).value: s.cell(r, 3).value for r in range(1, 60) if s.cell(r, 1).value}
        for label in ('إجمالي الشراء (الشبكة)', 'احتياج الفروع غير الطالبة', 'كمية الطالبين'):
            self.assertIn(label, rows)
            self.assertIn(f"'{F.COMPILED_TITLE}'!", str(rows[label]), label)
        self.assertNotIn('إجمالي الكمية الموزعة', rows)          # it pointed at the requesters only
        labels = [s.cell(r, 1).value for r in range(1, 60)]
        # the requesters' quantity and the non-requesting branches' need sit next to each other
        self.assertLessEqual(abs(labels.index('كمية الطالبين') - labels.index('احتياج الفروع غير الطالبة')), 1)

    def test_notes_describe_roles(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        text = ' '.join(str(wb['الشرح'].cell(r, 1).value) for r in range(1, wb['الشرح'].max_row + 1))
        self.assertIn('محتاج', text)
        self.assertIn('مستبعد', text)
        self.assertNotIn('عند اختيار طلبين أو أكثر', text)

    def test_compiled_sheet_built_for_one_request(self):
        self.assertIn(F.COMPILED_TITLE, F.build_workbook(_snap(), 1.5).sheetnames)

    def _cataflam_sheet(self, snap=None):
        from openpyxl import Workbook
        from apps.tests.test_network_plan import _cataflam
        wb = Workbook()
        wb.create_sheet('ملخص')
        ws = wb.create_sheet(F.COMPILED_TITLE)
        m = F._compiled_sheet(ws, snap or _cataflam(), 1.25, 0.8, 'recommended')
        return ws, m

    def test_compiled_every_branch_has_allocation_formulas(self):
        ws, m = self._cataflam_sheet()
        row = m['row_of']['CAT']
        c = m['cols']['130']                                   # 130 asked for nothing: still planned
        for key in ('fh', 'sh'):
            v = ws.cell(row, c[key]).value
            self.assertTrue(isinstance(v, str) and v.startswith('='), (key, v))
        self.assertIn('"محتاج"', ws.cell(row, c['role']).value)
        self.assertEqual(ws.cell(row, m['cols']['170']['role']).value, 'طالب')   # the requester is static
        for k in ('role', 'gr', 'gn'):                          # the cell map Task 4 reads
            self.assertIn(k, c)
        self.assertEqual(set(m) >= {'row_of', 'cols', 'nu', 'hl', 'first', 'last', 'total', 'n', 'tr', 'tp', 'tb',
                                    'th', 'ts', 'vb', 'vs', 'fa', 'ct', 'nb'}, True)

    def test_requester_max_uses_T_others_use_D(self):
        ws, m = self._cataflam_sheet()
        row = m['row_of']['CAT']
        self.assertIn(F.FILL_REF, ws.cell(row, m['cols']['170']['c']).value)
        self.assertIn(F.COV_REF, ws.cell(row, m['cols']['130']['c']).value)
        self.assertNotIn(F.FILL_REF, ws.cell(row, m['cols']['130']['c']).value)

    def test_excess_gated_by_need_and_pool_only_non_requesters(self):
        from openpyxl.utils import get_column_letter as L
        ws = None
        from openpyxl import Workbook
        wb = Workbook()
        wb.create_sheet('ملخص')
        ws = wb.create_sheet(F.COMPILED_TITLE)
        m = F._compiled_sheet(ws, _multi_snap(), 1, 1.5, 'requested')
        row, cols = m['row_of']['X'], m['cols']
        xf = ws.cell(row, cols['140']['x']).value                # donor-or-needy branch
        self.assertIn(f'{L(cols["140"]["g"])}{row}>0', xf)       # gated by its own need cell
        pool = ws.cell(row, [c for c in range(1, ws.max_column + 1) if ws.cell(5, c).value == 'فائض الفروع المانحة'][0]).value
        for b in ('130', '160', '170'):                          # requesters + excluded
            self.assertNotIn(f'{L(cols[b]["x"])}{row}', pool)
        for b in ('140', '150'):
            self.assertIn(f'{L(cols[b]["x"])}{row}', pool)

    def test_donor_give_chain_follows_build_time_excess_order(self):
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter as L
        wb = Workbook()
        wb.create_sheet('ملخص')
        ws = wb.create_sheet(F.COMPILED_TITLE)
        m = F._compiled_sheet(ws, _multi_snap(), 1, 1.5, 'requested')
        row, cols = m['row_of']['X'], m['cols']
        for b in ('140', '150'):
            for k in ('gr', 'gn'):
                v = ws.cell(row, cols[b][k]).value
                self.assertTrue(isinstance(v, str) and v.startswith('='), (b, k, v))
        # build-time excess: 150 gives 7, 140 gives 3 → 150 is first in the chain, 140 subtracts it
        self.assertNotIn(f'{L(cols["150"]["gr"])}{row}', ws.cell(row, cols['150']['gr']).value)
        self.assertIn(f'-{L(cols["150"]["gr"])}{row}', ws.cell(row, cols['140']['gr']).value)
        self.assertIn(f'-{L(cols["150"]["gn"])}{row}', ws.cell(row, cols['140']['gn']).value)

    def test_compiled_buy_header_and_new_totals(self):
        ws, _m = self._cataflam_sheet()
        heads = [str(ws.cell(5, c).value) for c in range(1, ws.max_column + 1)]
        for h in ('احتياج غير مطلوب', 'متبقي بالرئيسي', 'يعطي للطالبين', 'يعطي للمحتاجين', 'الدور'):
            self.assertIn(h, heads)
        self.assertTrue(any('قبل خصم أوامر الشراء المفتوحة' in h for h in heads))

    def test_excluded_branch_static_zero(self):
        from apps.tests.test_network_plan import _cataflam
        s = _cataflam()
        del s['stock']['140']                                  # branch 140 unread, no HQ copy
        ws, m = self._cataflam_sheet(s)
        row, c = m['row_of']['CAT'], m['cols']['140']
        self.assertEqual(ws.cell(row, c['role']).value, 'رصيد غير متاح — مستبعد')
        self.assertEqual(ws.cell(row, c['q']).value, 0)
        self.assertEqual(ws.cell(row, c['fh']).value, 0)

    def test_isr_sheet_other_branches_mirror_compiled_need_and_excess(self):
        """Final review #1: the request sheet's other branches use need at T (C5) and give nothing
        while needy — as «تجميعي» — not need at D with an ungated excess."""
        from openpyxl.utils import get_column_letter as L
        ws = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')['ISR 2616021']     # branch 160
        heads = [ws.cell(5, c).value for c in range(1, ws.max_column + 1)]
        self.assertNotIn('الاحتياج (حتى تغطية المانح)', heads)
        self.assertNotIn('الاحتياج (حتى تغطية الطالب)', heads)
        for row in (6, 7):                                       # X, Y
            c = _group_cols(ws, 'فرع 150')
            R, S, T = (f'{L(c[h])}{row}' for h in ('معدل البيع', 'الرصيد', 'بالطريق'))
            G, C = f'{L(c[NEED_T])}{row}', f'{L(c["الحد الأقصى"])}{row}'
            self.assertEqual(ws.cell(row, c[NEED_T]).value, f'=MAX(0,ROUNDUP({F.FILL_REF}*{R}-{S}-{T},0))')
            self.assertEqual(ws.cell(row, c['فائض قابل للنقل']).value, f'=IF({G}>0,0,MAX(0,ROUNDDOWN({S}-{C},0)))')
            self.assertIn(F.COV_REF, ws.cell(row, c['الحد الأقصى']).value)       # the ceiling stays at D
        # 170 has no stock read at all: excluded, static zeros (as «تجميعي»)
        c170 = _group_cols(ws, 'فرع 170')
        for h in (NEED_T, 'الحد الأقصى', 'فائض قابل للنقل'):
            self.assertEqual(ws.cell(6, c170[h]).value, 0, h)
        # 130 requests X itself (ISR 2613010): it never gives X, as in «تجميعي»; it may give Y
        c130 = _group_cols(ws, 'فرع 130')
        self.assertEqual(ws.cell(6, c130['فائض قابل للنقل']).value, 0)
        self.assertTrue(str(ws.cell(7, c130['فائض قابل للنقل']).value).startswith('=IF('))

    def test_requester_outside_the_branch_list_gets_columns(self):
        """Ruling Q1: the sheet's branches = the live list + every requester branch."""
        s = _multi_snap()
        s['isrs'].append({'isr': '2619001', 'branch': '190', 'for_branch': '100', 'date': '2026-10-04',
                          'approved': 1, 'value': 30.0, 'user': '11',
                          'lines': [{'code': 'X', 'qty': 3.0, 'cost': 10.0}]})
        s['isr_numbers'].append('2619001')
        self.assertIn('190', plan_network(s, 1, 1.5, 'requested')['branches'])
        F.compute(s, 1, 1.5, 'requested')                       # the screen still plans it
        wb = F.build_workbook(s, 1, 1.5, 'requested')
        ws = wb[F.COMPILED_TITLE]
        groups = [str(ws.cell(4, c).value) for c in range(1, ws.max_column + 1) if ws.cell(4, c).value]
        self.assertIn('فرع 190', groups)
        c = _group_cols(ws, 'فرع 190')
        self.assertEqual(ws.cell(6, c['الدور']).value, 'طالب')                 # X: it asked
        self.assertEqual(ws.cell(7, c['الدور']).value, 'رصيد غير متاح — مستبعد')   # Y: not read, not asked
        self.assertEqual(ws.cell(7, c[F.plan_label_formula()]).value, 0)
        isr = wb['ISR 2619001']
        heads = {isr.cell(5, k).value: k for k in range(1, isr.max_column + 1)}
        for h in (F.plan_label_formula(), 'إجمالي من الفروع', 'من الرئيسي', 'نقص (شراء)'):
            v = isr.cell(6, heads[h]).value
            self.assertTrue(isinstance(v, str) and f"'{F.COMPILED_TITLE}'!" in v, (h, v))

    def test_no_sales_requester_uses_the_network_rate_in_both_sheets(self):
        """Re-review: the requester does not sell B, other branches do — «تجميعي» and the request
        sheet must average the other branches' rate cells (not fall back to the seed)."""
        from openpyxl.utils import get_column_letter as L
        wb = F.build_workbook(_snap(), 1.5, 1.5, 'min')
        ws = wb[F.COMPILED_TITLE]
        crow = next(r for r in range(6, ws.max_row + 1) if ws.cell(r, 1).value == 'B')
        c160 = _group_cols(ws, 'فرع 160')
        q = ws.cell(crow, c160[F.plan_label_formula()]).value
        self.assertIn('AVERAGE(', q)
        for b in ('130', '140', '150'):
            self.assertIn(f'{L(_group_cols(ws, f"فرع {b}")["معدل البيع"])}{crow}', q, b)
        isr = wb['ISR 261609']
        heads = {isr.cell(5, c).value: c for c in range(1, isr.max_column + 1)}
        nw = isr.cell(7, heads['معدل الشبكة (للصنف بلا مبيعات)']).value         # line B
        self.assertTrue(str(nw).startswith('=IFERROR(AVERAGE('), nw)
        for b in ('130', '140', '150'):
            self.assertIn(f'{L(_group_cols(isr, f"فرع {b}")["معدل البيع"])}7', nw, b)

    def test_compiled_totals_survive_no_requester_columns(self):
        """An item whose requesters have no column (cannot happen after Q1) writes 0, never a bare '='."""
        from openpyxl import Workbook
        from apps.purchasing import network_plan as N
        real = N.plan_network

        def no_cols(*a, **k):
            p = real(*a, **k)
            p['branches'] = [b for b in p['branches'] if b not in p['items'][0]['requesters']]
            return p
        wb = Workbook()
        ws = wb.create_sheet(F.COMPILED_TITLE)
        with mock.patch.object(N, 'plan_network', side_effect=no_cols):
            m = F._compiled_sheet(ws, _multi_snap(), 1, 1.5, 'requested')
        row = m['row_of']['X']
        for key in ('tr', 'tp', 'tb', 'th', 'ts'):
            self.assertNotEqual(ws.cell(row, m[key]).value, '=', key)


def _two_isr_snap():
    """Item X asked by 160 (ISR 2616021, older) and 130 (ISR 2613010); the only donor is 150 with
    excess 7 (9 on the shelf, ceiling 2 at D=1)."""
    def isr(num, branch, date, qty):
        return {'isr': num, 'branch': branch, 'for_branch': '100', 'date': date, 'approved': 1, 'value': 0.0,
                'user': '11', 'lines': [{'code': 'X', 'qty': qty, 'cost': 10.0, 'price': 20}]}
    return {
        'isr_numbers': ['2616021', '2613010'],
        'isrs': [isr('2616021', '160', '2026-10-01', 6.0), isr('2613010', '130', '2026-10-02', 6.0)],
        'branches': ['130', '140', '150', '160', '170'], 'branch_names': {},
        'stock': {'130': {'X': 1.0}, '160': {'X': 1.0}, '150': {'X': 9.0}, '140': {}, '170': {}, '100': {}},
        'eng': {'X|130': [2.0, 0.0], 'X|160': [2.0, 0.0], 'X|150': [2.0, 0.0]},
        'names': {'X': 'ITEM X'}, 'down': [], 'run_id': 90, 'taken_at': '2026-10-18T10:00:00',
    }


def _cataflam_snap():
    rates = {'130': 14.5, '140': 19.09, '150': 13.49, '160': 37.72, '170': 14.47}
    stock = {'130': 4.5, '140': 5.0, '150': 8.0, '160': 14.0, '170': 5.0}
    return {
        'isr_numbers': ['1'],
        'isrs': [{'isr': '1', 'branch': '170', 'for_branch': '100', 'date': '2026-11-01', 'approved': 1,
                  'value': 0.0, 'user': '11',
                  'lines': [{'code': 'CAT', 'qty': 10.0, 'cost': 55.9, 'price': 86}]}],
        'branches': sorted(rates), 'branch_names': {},
        'stock': {**{b: {'CAT': v} for b, v in stock.items()}, '100': {'CAT': 20.0}},
        'eng': {f'CAT|{b}': [r, 0.0] for b, r in rates.items()},
        'names': {'CAT': 'CATAFLAM'}, 'down': [], 'run_id': 1, 'taken_at': '2026-11-29T10:00:00',
    }


@_NO_LABELS
@override_settings(SUPPLY_ERP_GROUPS='10,19,21,27')
class NetworkSliceTests(TestCase):
    """compute() is a slice of plan_network: one allocation, so two ISRs never share a donor twice."""

    def setUp(self):
        super().setUp()
        make_hq('100', self)
        cache.clear()
        p = mock.patch('apps.purchasing.isr_writer.build_items_plan', side_effect=_fake_items_plan)
        p.start()
        self.addCleanup(p.stop)

    def test_two_isrs_one_donor_never_over_promised(self):
        from apps.purchasing.models import IsrPush
        res = F.create_donor_returns(_two_isr_snap(), 1.0, fill=1.0, basis='requested')
        self.assertEqual(sum(c['qty'] for c in res['created']), 7)   # the donor's excess, not 7 + 7
        self.assertEqual({c['donor'] for c in res['created']}, {'150'})
        self.assertEqual(sum(sum(float(l['itemqty']) for l in p.lines_snapshot)
                             for p in IsrPush.objects.filter(branchcode='150')), 7)

    def test_compute_keeps_shape_and_adds_network(self):
        plan = F.compute(_cataflam_snap(), 1.25, 0.8, 'recommended')
        for k in ('coverage', 'fill_coverage', 'basis', 'basis_label', 'plan_label', 'no_sales_rule', 'run_id',
                  'taken_at', 'transit_days', 'down', 'fallback', 'notices', 'branches', 'isrs', 'totals'):
            self.assertIn(k, plan)
        r = plan['isrs'][0]
        line = r['lines'][0]
        for k in ('code', 'name', 'cost', 'qty', 'recommended', 'plan_qty', 'req', 'donors', 'hq_stock',
                  'network', 'from_branches', 'from_hq', 'shortage', 'hq_first', 'fill_ceiling',
                  'full_by_branches', 'full_overall', 'value_branches', 'value_shortage'):
            self.assertIn(k, line)
        for k in ('branch', 'donors', 'from_by_donor', 'totals', 'user_name', 'requester_from_hq_copy'):
            self.assertIn(k, r)
        self.assertIn('give', line['donors'][0])
        self.assertIn('role', line['donors'][0])
        self.assertEqual((line['plan_qty'], line['shortage'], line['from_hq']), (7, 0, 7))
        self.assertEqual(line['req']['ceiling'], 11.6)               # ceiling(14.47, T=0.8), not D
        net = plan['network']
        self.assertEqual(net['totals']['shortage'], 26)              # the Cataflam buy
        self.assertEqual(plan['totals']['shortage'], 0)              # this ISR is fully served
        it = net['items'][0]
        self.assertEqual((it['need_unrequested'], it['hq_left']), (39, 0))
        self.assertEqual(sorted(it['needy']), ['130', '140', '150', '160'])
        self.assertEqual(set(it['rows']['140']), {'role', 'need', 'plan', 'from_branches', 'from_hq',
                                                  'shortage', 'cover'})
        import json
        json.dumps(net)
        by = {d['branch']: d for d in line['donors']}
        self.assertEqual((by['140']['role'], by['140']['need'], by['140']['give']), ('needy', 11, 0))
        self.assertEqual(it['rows']['140']['cover'], 0.26)          # 5 / 19.09, rounded to 2 decimals

    def test_network_payload_sends_only_items_with_unrequested_need(self):
        net = F.compute(_multi_snap(), 1, 1.5, 'requested')['network']
        self.assertEqual(net['items'], [])                           # X and Y: no branch short that did not ask
        self.assertEqual(net['totals']['items'], 2)                  # …the totals still count everything
        self.assertEqual(net['totals']['shortage'], 5.0)                # X 3 + Y 2


def _walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _walk(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _walk(v)


def _help_entry(module, key):
    return next(d for d in _walk(module) if d.get('key') == key)


@_NO_LABELS
class WordingTests(TestCase):   # the workbook reads «بيانات الصنف» live
    """Final review #3 / #5: one name for C5 everywhere, and the help says what the file does."""
    def setUp(self):
        super().setUp()
        make_hq('100', self)

    def test_no_sales_rule_names_the_target_cover(self):
        t = F.no_sales_rule_text(1.5)
        self.assertIn('شهور التغطية المستهدفة', t)
        self.assertNotIn('تغطية الطالب', t)

    def test_workbook_has_no_old_cover_wording(self):
        wb = F.build_workbook(_multi_snap(), 1, 1.5, 'requested')
        text = ' '.join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                        if isinstance(c.value, str))
        for old in ('تغطية الطالب', '(حتى تغطية المانح)'):           # C4 itself stays «تغطية المانحين»
            self.assertNotIn(old, text, old)
        self.assertIn('شهور التغطية المستهدفة', text)

    def test_help_isrfill_describes_the_network_file(self):
        from apps.help.content import purchasing
        body = _help_entry(purchasing.SCREENS, 'isrfill')['body']
        self.assertNotIn('عند اختيار طلبين أو أكثر', body['ar'])
        self.assertNotIn('two or more requests selected', body['en'])
        self.assertNotIn('تغطية الفرع الطالب', body['ar'])
        self.assertIn('شهور التغطية المستهدفة', body['ar'])
        for word in ('طالب', 'محتاج', 'مانح', 'مستبعد', 'من فرع'):
            self.assertIn(word, body['ar'], word)
        for word in ('requester', 'needy', 'donor', 'excluded'):
            self.assertIn(word, body['en'], word)

    def test_help_mentions_the_network_card_on_wa_and_stock_check(self):
        from apps.help.content import purchasing, shortage
        wa = _help_entry(purchasing.SCREENS, 'wa')['body']
        self.assertIn('احتياج الشبكة', wa['ar'])
        self.assertIn('احتياج الشبكة', wa['en'])
        screen = _help_entry(shortage.SCREENS, 'shortage.list')
        texts = [d for d in _walk(screen) if 'ar' in d and 'فحص المخزون' in d['ar'] and 'احتياج الشبكة' in d['ar']]
        self.assertTrue(texts)
        self.assertTrue(all('احتياج الشبكة' in d['en'] for d in texts))

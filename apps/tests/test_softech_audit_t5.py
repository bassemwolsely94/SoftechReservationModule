"""
apps/tests/test_softech_audit_t5.py

SOFTECH logic audit 2026-12-16 — Task 5 (pricing, offers, points, personal, stock-control writers).
Every test uses fakes; SOFTECH is never reached.

  PRC-1  pack-price change records that items.itemsalestax was NOT updated (needs native capture)
  PRC-3  node push only when explicitly requested
  PRC-4  move into a contract tier with no personsdatacomm rows refused
  PRC-5  new tier code zero-padded + cp1256 label (switch)
  PRC-7  pack/unit price at 3 dp (switch)
  OFF-1  specialoffersitems.itemblock = 0 (switch) / refused without it
  OFF-2  real start time, finish 23:59:59 (switch)
  OFF-3  type-3 spend offers refused
  OFF-4  previous posdiscp stored, compare-and-set, real revert (switch), no double channel
  CUS-1/2 picpoints '100' / '0' / getdate() (switch, or explicit codes)
  PER-1  exactly one document, docdate in the key;  PER-2  effective_db_host, never HQ twice
  STK-2  stkbal column limits;  STK-3  no invented usercode
"""
from datetime import datetime
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.offers.models import Offer, PosdiscpChange
from .factories import make_branch, make_item, make_user
from .test_price_writer_cas import _Base as _PriceBase, _live


# ── a generic recording fake ──────────────────────────────────────────────────
class _Cur:
    """Records (sql, params); `answer(sql, params)` returns the rows a SELECT yields."""

    def __init__(self, answer=None):
        self.log, self.answer, self._rows = [], answer or (lambda sql, p: []), []
        self.description = None

    def execute(self, sql, params=None):
        self.log.append((' '.join(sql.split()), list(params or [])))
        self._rows = list(self.answer(sql, list(params or [])) or []) if sql.lstrip().upper().startswith('SELECT') else []

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows, self._rows = self._rows, []
        return rows

    def close(self):
        pass

    def sqls(self, head):
        return [s for s, _ in self.log if s.upper().startswith(head)]


class _Conn:
    def __init__(self, cur):
        self.cur, self.log = cur, []

    def cursor(self):
        return self.cur

    def begin(self):
        self.log.append('begin')

    def commit(self):
        self.log.append('commit')

    def rollback(self):
        self.log.append('rollback')

    def close(self):
        pass


ON = dict(WRITER_INSTANCE=True)


# ── PRC-7 / PRC-1 ─────────────────────────────────────────────────────────────
@override_settings(WRITER_INSTANCE=True, PRICING_SOFTECH_WRITE_ENABLED=True)
class PriceRoundingTests(_PriceBase):

    def test_default_keeps_four_decimals(self):
        table = _live()
        self.assertEqual(self._approve(self._req(), table).status_code, 200)
        self.assertEqual(table.row['unitsaleprice'], 33.3333)

    @override_settings(PRICING_PRICE_3DP_ENABLED=True)
    def test_switch_rounds_pack_and_unit_price_to_three(self):
        table = _live()
        req = self._req(new={'pack_price': '100.0004'})
        self.assertEqual(self._approve(req, table).status_code, 200)
        self.assertEqual(table.row['itemsaleprice'], 100.0)          # decimal(10,3)
        self.assertEqual(table.row['unitsaleprice'], 33.333)         # decimal(10,3)
        self.assertEqual(table.row['itemsaleprice_tax'], 114.0)      # decimal(11,4) keeps 4

    def test_itemsalestax_not_updated_is_recorded(self):
        table = _live()
        req = self._req()
        self._approve(req, table)
        self.assertIn('PRC-1', req.executed_values['_itemsalestax'])
        self.assertNotIn('itemsalestax', [k.lower() for k in table.row if k == 'itemsalestax'])

    @override_settings(PRICING_PRICE_3DP_ENABLED=True)
    def test_preview_follows_the_switch(self):
        from apps.discount_approvals.services import compute_derived_preview
        self.assertEqual(compute_derived_preview('100', 3, '14')['unit_price'], '33.333')


# ── PRC-3 ─────────────────────────────────────────────────────────────────────
@override_settings(WRITER_INSTANCE=True, REPLICATION_REPAIR_ENABLED=True)
class ForcePushTests(TestCase):

    def test_push_refused_unless_requested(self):
        from apps.discount_approvals import replication as R
        with mock.patch.object(R, '_force_replication_locked') as locked:
            out = R.force_replication('X1', mode='push')
        self.assertEqual(out['error'], 'push_not_requested')
        locked.assert_not_called()

    def test_both_without_request_is_restamp_only(self):
        from apps.discount_approvals import replication as R
        with mock.patch.object(R, '_force_replication_locked',
                               return_value={'restamped': True, 'pushed': {}}) as locked:
            out = R.force_replication('X2', mode='both')
        self.assertEqual(locked.call_args.args[1], 'restamp')
        self.assertEqual(out['push_skipped'], 'push_not_requested')

    def test_explicit_push_runs(self):
        from apps.discount_approvals import replication as R
        with mock.patch.object(R, '_force_replication_locked',
                               return_value={'restamped': True, 'pushed': {'130': 'ok'}}) as locked:
            R.force_replication('X3', mode='both', allow_push=True)
        self.assertEqual(locked.call_args.args[1], 'both')


# ── PRC-4 / PRC-5 ─────────────────────────────────────────────────────────────
@override_settings(WRITER_INSTANCE=True, PRICING_SOFTECH_WRITE_ENABLED=True)
class TierGuardTests(TestCase):

    def _run(self, comm_rows):
        from apps.discount_approvals import alignment
        item = make_item(name='T', softech_id='T01')
        state = {'cls': '00010'}

        def answer(sql, p):
            if 'personsdatacomm' in sql:
                return [(comm_rows,)]
            if 'itemstoreclassif' in sql:
                return [(state['cls'],)]
            return []
        cur = _Cur(answer)
        orig = cur.execute

        def execute(sql, params=None):
            orig(sql, params)
            if sql.upper().startswith('UPDATE'):
                state['cls'] = params[0]
        cur.execute = execute
        with mock.patch('config.sybase.get_sybase_connection', return_value=_Conn(cur)):
            err, res = alignment.apply_classification_changes(
                [{'item_id': item.id, 'store_classif': '00013'}], 'U1')
        return err, res, cur

    def test_tier_without_contract_rows_refused(self):
        err, res, cur = self._run(0)
        self.assertIsNone(err)
        self.assertFalse(res[0]['ok'])
        self.assertIn('personsdatacomm', res[0]['error'])
        self.assertEqual(cur.sqls('UPDATE'), [])

    def test_tier_with_contract_rows_written(self):
        err, res, cur = self._run(4)
        self.assertTrue(res[0]['ok'])
        self.assertEqual(len(cur.sqls('UPDATE')), 1)

    def test_next_code_padded_only_with_switch(self):
        from apps.discount_approvals.alignment import _next_code
        cur = _Cur(lambda sql, p: [(12, 5)])
        self.assertEqual(_next_code(cur, 'custdiscpclassif', 'custdiscpcode'), '13')
        with override_settings(PRICING_TIER_NATIVE_FORMAT_ENABLED=True):
            self.assertEqual(_next_code(cur, 'custdiscpclassif', 'custdiscpcode'), '00013')

    @override_settings(PRICING_TIER_NATIVE_FORMAT_ENABLED=True)
    def test_new_tier_label_sent_as_cp1256(self):
        from apps.discount_approvals import alignment

        class _TierCur(_Cur):
            def execute(self, sql, params=None):
                super().execute(sql, params)
                if 'SELECT *' in sql:
                    self.description = [('custdiscpcode',), ('custdiscpdescr',), ('modif_lastupdate',)]
        cur = _TierCur(lambda sql, p: (
            [('00001', 'x', None)] if 'SELECT *' in sql else
            [(12, 5)] if 'MAX(' in sql else
            [] if 'SELECT 1' in sql else [('ok',)]))
        with mock.patch('config.sybase.get_sybase_connection', return_value=_Conn(cur)):
            err, out = alignment.create_new_tier('store', 'محلى 20 %', 'U1')
        self.assertIsNone(err)
        self.assertEqual(out['code'], '00013')
        ins = [p for s, p in cur.log if s.startswith('INSERT')][0]
        self.assertIn('محلى 20 %'.encode('cp1256').decode('latin-1'), ins)


# ── OFF-1 / OFF-2 / OFF-3 / OFF-4 (Channel B) ─────────────────────────────────
def _offer(**kw):
    kw.setdefault('require_stock', False)
    return Offer.objects.create(status='active', **kw)


class ChannelBTests(TestCase):

    def setUp(self):
        self.gift, self.t1, self.t2 = (make_item(name=c, softech_id=c) for c in ('G', 'T1', 'T2'))
        _, self.admin, _ = make_user('t5_cb', role='admin')
        self.admin.softech_user_id = '19'
        self.admin.save()

    def test_spend_offer_refused(self):
        from apps.offers.channel_b import plan_channel_b
        o = _offer(name='s', offer_type='spend_threshold', target_all=True,
                   min_basket_amount=Decimal('100'), get_qty=1, gift_item=self.gift)
        plan = plan_channel_b(o)
        self.assertFalse(plan['eligible'])
        self.assertIn('classifcode', plan['reason'])

    @override_settings(WRITER_INSTANCE=True, POS_OFFERS_PROMO_WRITE_ENABLED=True)
    def test_extra_items_refused_without_itemblock_switch(self):
        from apps.offers import channel_b
        o = _offer(name='g', offer_type='gift', buy_qty=1, get_qty=1, gift_item=self.gift)
        o.items.add(self.t1, self.t2)
        with mock.patch.object(channel_b, '_write_specialoffer') as w:
            res = channel_b.apply_channel_b(o, actor=self.admin, commit=True, confirm=True)
        self.assertEqual(res['error'], 'itemblock_disabled')
        w.assert_not_called()

    @override_settings(WRITER_INSTANCE=True, OFFERS_ITEMBLOCK_ENABLED=True)
    def test_itemblock_sent_with_switch(self):
        from apps.offers import channel_b
        plan = {'rows': [{'specialoffertype': 1, 'branchcode': '-1', 'specialoffer_startdate': '2026-12-16',
                          'specialoffer_finishdate': '2026-12-31', 'itemqty_from': 1, 'itemqty_to': 0,
                          'specialoffer_itemcode': 'T1', 'bonus_itemcode': 'G', 'bonus_itemqty': 1,
                          'offer_by_percent': '0', 'classifcode': '', 'storecode': '', 'producercode': ''}],
                'extra_items': ['T2']}
        cur = _Cur(lambda sql, p: [(5,)] if 'MAX(offersno)' in sql or 'COUNT' in sql else [])
        with mock.patch('config.sybase.get_sybase_connection', return_value=_Conn(cur)):
            channel_b._insert_specialoffer(plan, '19')
        items_ins = [s for s in cur.sqls('INSERT') if 'specialoffersitems' in s][0]
        self.assertIn('itemblock', items_ins)
        self.assertIn('VALUES (?, ?, 1, 0, ?, GETDATE())', items_ins)

    def test_dates_legacy_and_switch(self):
        from apps.offers.channel_b import _dates
        o = _offer(name='p', offer_type='percent', value=Decimal('10'),
                   starts_at=timezone.make_aware(datetime(2026, 12, 20, 9, 30)),
                   ends_at=timezone.make_aware(datetime(2026, 12, 25, 0, 0)))
        self.assertEqual(_dates(o), ('2026-12-20', '2026-12-25'))
        with override_settings(WRITER_INSTANCE=True, OFFERS_PROMO_DATETIME_ENABLED=True):
            self.assertEqual(_dates(o), ('2026-12-20 09:30:00', '2026-12-25 23:59:59'))

    @override_settings(WRITER_INSTANCE=True, POS_OFFERS_PROMO_WRITE_ENABLED=True)
    def test_percent_refused_while_channel_a_holds_the_item(self):
        from apps.offers import channel_b
        a = _offer(name='A', offer_type='percent', value=Decimal('20'))
        PosdiscpChange.objects.create(offer=a, softech_id='T1', previous_posdiscp=0, applied_posdiscp=20)
        o = _offer(name='B', offer_type='percent', value=Decimal('25'))
        o.items.add(self.t1)
        with mock.patch.object(channel_b, '_write_specialoffer') as w:
            res = channel_b.apply_channel_b(o, actor=self.admin, commit=True, confirm=True)
        self.assertEqual(res['error'], 'posdiscp_active')
        w.assert_not_called()


# ── OFF-4 (Channel A) ─────────────────────────────────────────────────────────
class _Posdiscp:
    """items.posdiscp per itemcode + the active native type-2 offers, behind a fake cursor."""

    def __init__(self, values, type2=()):
        self.values, self.type2, self.cur = dict(values), set(type2), None

    def conn(self):
        def answer(sql, p):
            if 'specialoffers' in sql:
                return [(c,) for c in p if c in self.type2]
            if 'SELECT posdiscp' in sql:
                return [(self.values[p[0]],)] if p[0] in self.values else []
            return []
        cur = _Cur(answer)
        orig = cur.execute

        def execute(sql, params=None):
            orig(sql, params)
            if sql.upper().startswith('UPDATE'):
                new, _uc, code, guard = params
                if code in self.values and abs(self.values[code] - guard) < 0.005:
                    self.values[code] = new
        cur.execute = execute
        self.cur = cur
        return _Conn(cur)


class ChannelATests(TestCase):

    def setUp(self):
        self.a = make_item(name='A', softech_id='A')
        self.b = make_item(name='B', softech_id='B')
        self.o = _offer(name='flat', offer_type='percent', value=Decimal('25'))
        self.o.items.add(self.a, self.b)
        _, self.admin, _ = make_user('t5_ca', role='admin')
        self.admin.softech_user_id = '19'
        self.admin.save()

    def _apply(self, table):
        from apps.offers.channel_a import apply_posdiscp
        with mock.patch('config.sybase.get_sybase_connection', side_effect=lambda: table.conn()):
            return apply_posdiscp(self.o, actor=self.admin, commit=True, confirm=True)

    @override_settings(WRITER_INSTANCE=True, POS_OFFERS_POSDISCP_WRITE_ENABLED=True)
    def test_previous_value_stored_and_channel_b_item_skipped(self):
        table = _Posdiscp({'A': 7.5, 'B': 0.0}, type2={'B'})
        res = self._apply(table)
        self.assertEqual(res['written'], 1)
        self.assertEqual(table.values, {'A': 25.0, 'B': 0.0})
        ch = PosdiscpChange.objects.get(offer=self.o)
        self.assertEqual((ch.softech_id, ch.previous_posdiscp, ch.applied_posdiscp),
                         ('A', Decimal('7.50'), Decimal('25.00')))
        self.assertIn('in_channel_b', [r.get('error') for r in res['results']])
        upd = table.cur.sqls('UPDATE')[0]
        self.assertIn('ABS(ISNULL(posdiscp, 0) - ?) < 0.005', upd)      # compare-and-set

    @override_settings(WRITER_INSTANCE=True, POS_OFFERS_POSDISCP_WRITE_ENABLED=True)
    def test_revert_needs_its_own_switch(self):
        from apps.offers.channel_a import revert_posdiscp
        PosdiscpChange.objects.create(offer=self.o, item=self.a, softech_id='A',
                                      previous_posdiscp=Decimal('7.5'), applied_posdiscp=Decimal('25'))
        with mock.patch('config.sybase.get_sybase_connection') as connect:
            res = revert_posdiscp(self.o, actor=self.admin, commit=True, confirm=True)
        self.assertFalse(res['applied'])
        self.assertEqual(res['plan']['changes'][0]['new_posdiscp'], 7.5)
        connect.assert_not_called()

    @override_settings(WRITER_INSTANCE=True, POS_OFFERS_POSDISCP_WRITE_ENABLED=True,
                       OFFERS_POSDISCP_REVERT_ENABLED=True)
    def test_real_revert_restores_previous_and_skips_changed_items(self):
        from apps.audit.models import AuditLog
        from apps.offers.channel_a import revert_posdiscp
        ca = PosdiscpChange.objects.create(offer=self.o, item=self.a, softech_id='A',
                                           previous_posdiscp=Decimal('7.5'), applied_posdiscp=Decimal('25'))
        cb = PosdiscpChange.objects.create(offer=self.o, item=self.b, softech_id='B',
                                           previous_posdiscp=Decimal('0'), applied_posdiscp=Decimal('25'))
        table = _Posdiscp({'A': 25.0, 'B': 30.0})           # B changed natively since
        with mock.patch('config.sybase.get_sybase_connection', side_effect=lambda: table.conn()):
            res = revert_posdiscp(self.o, actor=self.admin, commit=True, confirm=True)
        self.assertEqual(res['written'], 1)
        self.assertEqual(table.values, {'A': 7.5, 'B': 30.0})
        ca.refresh_from_db(); cb.refresh_from_db()
        self.assertIsNotNone(ca.reverted_at)
        self.assertIsNone(cb.reverted_at)
        self.assertEqual(cb.revert_result, 'changed_since')
        self.a.refresh_from_db()
        self.assertEqual(self.a.pos_discp, Decimal('7.5'))
        self.assertTrue(AuditLog.objects.filter(action='softech_posdiscp_reverted').exists())

    def test_revert_endpoint_admin_only(self):
        _, _, sup = make_user('t5_sup', role='supervisor')
        self.assertEqual(sup.post(f'/api/offers/{self.o.id}/posdiscp-revert/').status_code, 403)


# ── CUS-1 / CUS-2 ─────────────────────────────────────────────────────────────
@override_settings(WRITER_INSTANCE=True, LOYALTY_SOFTECH_WRITE_ENABLED=True)
class PicpointsRowTests(SimpleTestCase):

    def _insert(self, **kw):
        from apps.loyalty import pic_bridge
        from config import writers
        cur = _Cur()
        # another test module can import pic_bridge while config.writers.writer_allowed is mocked,
        # binding the mock into pic_bridge for good — pin the real gate here.
        with mock.patch.object(pic_bridge, 'writer_allowed', new=writers.writer_allowed), \
                mock.patch.object(pic_bridge, 'get_sybase_connection', return_value=_Conn(cur)), \
                mock.patch.object(pic_bridge, 'read_softech_points', side_effect=[10, 15]):
            pic_bridge.adjust_softech_points('PIC1', 5, reason='r', operator='op', **kw)
        return cur.log[0]

    def test_legacy_row_without_switch(self):
        sql, params = self._insert()
        self.assertIn('CRM', params[3])
        self.assertEqual(params[4], 'ADJ')

    @override_settings(LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED=True)
    def test_native_row_with_switch(self):
        sql, params = self._insert()
        self.assertIn('getdate(), ?, ?, ?, 0, getdate()', sql)
        self.assertEqual(params, ['PIC1', 5, '100', '0', 'r', 'op'])

    def test_explicit_codes_keep_the_legacy_row_with_switch_off(self):
        # Fix round 1: codes passed by a caller (D-11) never force the native row.
        from apps.loyalty.pic_bridge import POINTS_BRANCH, POINTS_DOCCODE
        sql, params = self._insert(branchcode=POINTS_BRANCH, doccode=POINTS_DOCCODE)
        self.assertNotIn('getdate()', sql)
        self.assertIn('CRM', params[3])
        self.assertEqual(params[4], 'ADJ')

    @override_settings(LOYALTY_PICPOINTS_NATIVE_ROW_ENABLED=True)
    def test_explicit_codes_used_with_switch_on(self):
        from apps.loyalty.pic_bridge import POINTS_BRANCH, POINTS_DOCCODE
        sql, params = self._insert(branchcode=POINTS_BRANCH, doccode=POINTS_DOCCODE)
        self.assertEqual(params[2:4], ['100', '0'])
        self.assertIn('getdate()', sql)


# ── PER-1 / PER-2 ─────────────────────────────────────────────────────────────
@override_settings(WRITER_INSTANCE=True, PERSONAL_COMMENT_WRITE_ENABLED=True)
class CommentKeyTests(TestCase):

    def _write(self, rows, readback=('new',)):
        from apps.personal import writeback
        cur = _Cur(lambda sql, p: rows if 'cust_branch_code' in sql else [readback])
        with mock.patch.object(writeback, 'get_sybase_connection', return_value=_Conn(cur)):
            out = writeback.write_document_comment(branchcode='NOSRV', doccode='10', docnumber='5',
                                                   comment='new', expected_person_code='5014')
        return out, cur

    def test_two_documents_with_one_number_refused(self):
        from apps.personal.writeback import CommentWriteError
        with self.assertRaises(CommentWriteError) as cm:
            self._write([('5014', 'a', datetime(2025, 1, 1)), ('9999', 'b', datetime(2026, 1, 1))])
        self.assertEqual(cm.exception.status, 409)

    def test_update_keyed_with_the_documents_docdate(self):
        out, cur = self._write([('5014', 'a', datetime(2026, 3, 4))])
        self.assertEqual(out['hq_result'], 'ok')
        sql, params = [(s, p) for s, p in cur.log if s.startswith('UPDATE')][0]
        self.assertIn('docdate = ?', sql)
        self.assertEqual(params[-1], '2026-03-04 00:00:00')

    def test_branch_target_uses_effective_host_never_hq(self):
        from apps.personal.writeback import _branch_target
        b = make_branch(softech_id='T5B')
        with override_settings(SYBASE_HOST='10.0.0.1'):
            self.assertIsNone(_branch_target('T5B'))              # no own host → would be HQ
            b.db_host = ' 10.0.0.9 '
            b.save()
            host, port, db = _branch_target('T5B')
        self.assertEqual(host, '10.0.0.9')
        self.assertIsNone(_branch_target('100'))


# ── STK-2 / STK-3 ─────────────────────────────────────────────────────────────
class StockLimitTests(SimpleTestCase):

    def test_refresh_sql_never_overflows_maxnowqty(self):
        from apps.purchasing.rate_writer import _refresh_maxqty_sql
        self.assertIn('monthlyqty * maxnowqtymonths <= 999999.9', _refresh_maxqty_sql("'1'", "'2'", "'3'", ['A']))

    def test_coverage_above_column_limit_refused(self):
        from apps.purchasing.coverage_writer import build_coverage_plan
        with self.assertRaises(ValueError):
            build_coverage_plan(coverage_months=100)

    @override_settings(WRITER_INSTANCE=True, COVERAGE_WRITER_ENABLED=True, SOFTECH_PROBES_ENABLED=True)
    def test_probe_marker_overflow_refused_before_write(self):
        from apps.purchasing import coverage_writer as cw
        cur = _Cur(lambda sql, p: [(99.5,)])
        with mock.patch('apps.branches.models.Branch.objects') as objs, \
                mock.patch.object(cw, 'resolve_store', return_value='01'), \
                mock.patch.object(cw, '_read_conn_for_target', return_value=_Conn(cur)), \
                mock.patch.object(cw, '_service_usercode', return_value='1'):
            objs.get.return_value = mock.Mock()
            with self.assertRaises(ValueError):
                cw.probe_coverage_write('130', 'X', confirm=True)
        self.assertEqual(cur.sqls('UPDATE'), [])

    @override_settings(ERP_SERVICE_USERCODE='')
    def test_shortage_write_refused_without_service_usercode(self):
        from apps.purchasing import shortage_writer as sw
        with mock.patch('config.sybase.get_sybase_connection') as connect:
            with self.assertRaises(sw.ShortageNoUsercode):
                sw._write_softech('X', True, None)
        connect.assert_not_called()


@override_settings(WRITER_INSTANCE=True, SHORTAGE_SOFTECH_WRITE_ENABLED=True, ERP_SERVICE_USERCODE='')
class ShortageNoUsercodeTests(TestCase):

    def test_item_queued_with_its_own_reason_not_softech_unavailable(self):
        from apps.purchasing import shortage_writer as sw
        item = make_item(name='S', softech_id='T5S01')
        item.in_shortage = True
        item.save()
        with mock.patch('config.sybase.get_sybase_connection') as connect, \
                self.assertLogs('apps.purchasing.shortage_writer', 'WARNING') as logs:
            self.assertFalse(sw.push_item(item))
        connect.assert_not_called()
        item.refresh_from_db()
        self.assertFalse(item.shortage_softech_synced)
        self.assertEqual(item.shortage_softech_error, sw.NO_USERCODE_REASON[:300])
        self.assertIn('no service usercode configured', logs.output[0])
        self.assertNotIn('SOFTECH unavailable', logs.output[0])

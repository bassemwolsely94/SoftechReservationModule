"""S2 task 2: plan from saved lots, live re-check, stamp lookup, direct availability. No SOFTECH contact."""
import datetime
from decimal import Decimal
from unittest import mock

from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_hq
from apps.transfers import writer as W
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem

D = datetime.date
ON = 'apps.transfers.writer.writer_allowed'
SEL = 'apps.transfers.softech_125.select_rows'


class FakeRows:
    """select_rows stand-in: answers by table name; records every (sql, params)."""

    def __init__(self, items=None, stkbal=None, expiry=None, stktransm=None):
        self.tables = {'items': items or [], 'stkbalexpiry': expiry or [], 'stkbal': stkbal or [],
                       'stktransm': stktransm or []}
        self.calls = []

    def __call__(self, conn, sql, params=None):
        self.calls.append((sql, list(params or [])))
        low = sql.lower()
        for name in ('stkbalexpiry', 'stkbal', 'stktransm', 'items'):    # longest-first: stkbal is a prefix
            if f'from {name}' in low:
                return list(self.tables[name])
        raise AssertionError(sql)


class PlanAndChecksTests(wf.WorkflowBase):
    def setUp(self):
        super().setUp()
        self.hq = make_hq('100', testcase=self)
        self.b170.db_host = '10.0.0.170'
        self.tr =TransferRequest.objects.create(
            requesting_branch=self.b150, supplying_branch=self.b170, created_by=self.req,
            reviewed_by=self.mgr, status='packed')
        self.mgr.softech_user_id = '1509'
        self.mgr.save()
        self.line1 = TransferRequestItem.objects.create(request=self.tr, item=self.i1, quantity=Decimal('3'))
        self.line2 = TransferRequestItem.objects.create(request=self.tr, item=self.i2, quantity=Decimal('1'))

    def lot(self, line, packed, expiry=D(2027, 1, 31), store='170', batch='', unit='pack', qty=None):
        return TransferLot.objects.create(line=line, expiry=expiry, storecode=store, batch=batch,
                                          qty=Decimal(qty if qty is not None else packed), unit=unit,
                                          packed_qty=Decimal(packed))

    def live_rows(self, nowqty='10', lots=(('2027-01-31', '5', ''),)):
        return FakeRows(
            items=[{'itemexpiry': '1', 'itemsaleprice': 12, 'itemsalestax': 0, 'itemcostprice': 8, 'packqty': 3}],
            stkbal=[{'nowqty': nowqty, 'nowcostprice': '7.5'}],
            expiry=[{'itemexpirydate': datetime.datetime.fromisoformat(d), 'itemqty': q, 'batchno': b}
                    for d, q, b in lots])

    # ── direct_refusal ──
    def test_direct_refusal_order(self):
        sw = {'sw': True}
        with mock.patch(ON, side_effect=lambda f: sw['sw']):
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), '')
            sw['sw'] = False
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الإدخال المباشر غير مفعّل')
            sw['sw'] = True
            # 110 beats HQ / host / user
            b110 = wf.make_branch('فرع 110', '110')
            self.tr.requesting_branch = b110
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
            self.tr.requesting_branch = self.b150
            self.tr.supplying_branch = b110
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
            self.tr.supplying_branch = self.hq            # HQ = hq_code(), never a literal
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'الإدخال المباشر غير متاح من المركز الرئيسي — يُرسل بطلب ISR')
            self.tr.supplying_branch = self.b170
            self.b170.db_host = ''
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'الفرع المصدر ليس له خادم سوفتك خاص — استخدم الإدخال اليدوي')
            self.b170.db_host = '10.0.0.170'
            self.mgr.softech_user_id = ''
            self.assertEqual(W.direct_refusal(self.tr, self.mgr),
                             'ليس لديك كود مستخدم في سوفتك — لا يمكن اختيار الإدخال المباشر')
            self.mgr.softech_user_id = '1509'
            self.assertEqual(W.direct_refusal(self.tr, self.mgr), '')

    # ── build_plan ──
    def test_build_plan_from_packed_lots(self):
        self.lot(self.line1, '2', D(2027, 1, 31), batch='B1')
        self.lot(self.line1, '0', D(2028, 1, 31))                       # nothing packed: no line
        self.lot(self.line2, '0.33333', D(2027, 1, 31), unit='strip', qty='1')
        fake = self.live_rows()
        with mock.patch(SEL, fake):
            plan = W.build_plan(object(), self.tr)
        self.assertEqual(len(plan.lines), 2)
        a, b = plan.lines
        self.assertEqual((a.itemcode, a.qty, a.unit, a.expiry, a.batch), ('IT001', Decimal('2'), 'pack',
                                                                         D(2027, 1, 31), 'B1'))
        self.assertEqual((b.itemcode, b.qty, b.unit), ('IT002', Decimal('0.33333'), 'pack'))
        self.assertEqual((a.packqty, a.stock_before, a.cost, a.saleprice, a.listcost),
                         (3, Decimal('10'), Decimal('7.5'), Decimal('12'), Decimal('8')))
        self.assertEqual((plan.branchcode, plan.storecode, plan.to_branchcode, plan.to_storecode),
                         ('170', '170', '150', '150'))
        self.assertEqual((plan.usercode, plan.reference), ('1509', f'TR{self.tr.pk}'))

    # ── recheck ──
    def test_recheck_other_store_refused(self):
        self.lot(self.line1, '2', store='171')
        with mock.patch(SEL, self.live_rows()):
            self.assertEqual(W.recheck(object(), self.tr), 'تشغيلة في مخزن غير المخزن الرئيسي للفرع — أعد التجهيز')

    def test_recheck_lot_short_refused(self):
        self.lot(self.line1, '3')
        with mock.patch(SEL, self.live_rows(lots=(('2027-01-31', '2', ''),))):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')

    def test_recheck_item_total_short_refused(self):
        self.lot(self.line1, '3')
        with mock.patch(SEL, self.live_rows(nowqty='2')):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')

    def test_recheck_ok_returns_empty(self):
        self.lot(self.line1, '3')
        self.lot(self.line1, '0.5', D(2027, 1, 31))                     # same lot twice: summed to 3.5
        with mock.patch(SEL, self.live_rows(lots=(('2027-01-31', '4', ''),))):
            self.assertEqual(W.recheck(object(), self.tr), '')

    # ── lookup_stamp ──
    def test_lookup_stamp_queries_vf2(self):
        fake = FakeRows(stktransm=[{'docnumber': 26200}, {'docnumber': 26201}])
        with mock.patch(SEL, fake):
            got = W.lookup_stamp(object(), '170', 'TR7')
        self.assertEqual(got, [26200, 26201])
        sql, params = fake.calls[0]
        self.assertIn('vf2 = ?', sql)
        self.assertIn("doccode = '125'", sql)
        self.assertEqual(params, ['170', 'TR7'])

    # ── connect_sender ──
    def test_connect_sender_never_falls_back(self):
        self.b170.db_host = ''
        with mock.patch('apps.transfers.writer.get_branch_connection') as gc:
            with self.assertRaises(W.SenderUnreachable):
                W.connect_sender(self.tr)
        gc.assert_not_called()

    def test_connect_sender_wraps_errors_without_host(self):
        self.b170.db_host = '10.9.9.9'
        with mock.patch('apps.transfers.writer.get_branch_connection', side_effect=OSError('10.9.9.9 secret')):
            with self.assertRaises(W.SenderUnreachable) as cm:
                W.connect_sender(self.tr)
        self.assertNotIn('10.9.9.9', str(cm.exception))
        self.assertNotIn('secret', str(cm.exception))

    def test_connect_sender_never_asks_for_isolation_0(self):
        # M6: the stamp lookup / adoption must only see committed rows — no dirty-read option is passed
        self.b170.db_host = '10.0.0.170'
        with mock.patch('apps.transfers.writer.get_branch_connection') as gc:
            W.connect_sender(self.tr)
        gc.assert_called_once()
        self.assertEqual(len(gc.call_args.args), 3)            # host, port, db name — nothing else
        self.assertEqual(gc.call_args.kwargs, {})
        flat = ' '.join(str(a).lower() for a in gc.call_args.args)
        for word in ('isolation', 'dirty', 'read_uncommitted'):
            self.assertNotIn(word, flat)


# ── S2 task 3: write_transfer — lock, claim, lookup, re-check, guarded batch, settle ─────────────────
from django.db import connection                                       # noqa: E402
from django.test import override_settings                              # noqa: E402
from django.utils import timezone                                      # noqa: E402

from apps.audit.models import AuditLog                                 # noqa: E402
from apps.transfers import writer_125 as W125                          # noqa: E402

SWITCH_ON = override_settings(WRITER_INSTANCE=True, TRANSFER_125_WRITER_ENABLED=True)
RUN = 'apps.transfers.writer_125._run_sets'


def batch_sets(docnumber=26200, hdr=1, lines=1, err=0, verified=1, existing=0, existing_count=0):
    """What the 125 batch returns: the nine capture sets, then the final status row."""
    cap = {'cols': ['itemcode', 'nowqty'], 'rows': [['IT001', '10']]}
    status = {'cols': ['docnumber', 'hdr', 'lines', 'err', 'verified', 'existing', 'existing_count',
                       'guard_again'],
              'rows': [[str(docnumber), str(hdr), str(lines), str(err), str(verified), str(existing),
                        str(existing_count), '-1']]}
    return [cap] * len(W125.CAPTURE_SETS) + [status]


class WriteTransferTests(wf.WorkflowBase):
    def setUp(self):
        super().setUp()
        self.hq = make_hq('100', testcase=self)
        self.b170.db_host = '10.0.0.170'
        self.b170.save()
        self.mgr.softech_user_id = '1509'
        self.mgr.save()
        self.tr = TransferRequest.objects.create(
            requesting_branch=self.b150, supplying_branch=self.b170, created_by=self.req,
            reviewed_by=self.mgr, status='packed', vehicle='direct')
        self.line = TransferRequestItem.objects.create(request=self.tr, item=self.i1, quantity=Decimal('3'))
        self.lot = TransferLot.objects.create(line=self.line, expiry=D(2027, 1, 31), storecode='170',
                                              qty=Decimal('3'), unit='pack', packed_qty=Decimal('3'))
        self.plan = W125.Doc125Plan(
            branchcode='170', storecode='170', to_branchcode='150', to_storecode='150', usercode='1509',
            reference=f'TR{self.tr.pk}',
            lines=[W125.Doc125Line(itemcode='IT001', qty=Decimal('3'), unit='pack', packqty=1,
                                   expiry=D(2027, 1, 31), stock_before=Decimal('10'), cost=Decimal('7.5'),
                                   saleprice=Decimal('12'), saletax=Decimal('0'), listcost=Decimal('8'))])
        self.conn = mock.MagicMock()

    def patches(self, *, lookup=(), lookup_seq=None, recheck='', run=None, run_error=None, run_seq=None,
                connect=None):
        """Patch every SOFTECH touch point. Returns (run mock, audit_softech_write mock)."""
        if run_seq is not None:
            run_mock = mock.MagicMock(side_effect=run_seq)
        elif run_error is not None:
            run_mock = mock.MagicMock(side_effect=run_error)
        else:
            run_mock = mock.MagicMock(return_value=batch_sets() if run is None else run)
        audit_mock = mock.MagicMock()
        for target, kw in (
                ('apps.transfers.writer.connect_sender', connect or {'return_value': self.conn}),
                ('apps.transfers.writer.node_identity_error', {'return_value': ''}),
                ('apps.transfers.writer.lookup_stamp',
                 {'side_effect': lookup_seq} if lookup_seq is not None else {'return_value': list(lookup)}),
                ('apps.transfers.writer.recheck', {'return_value': recheck}),
                ('apps.transfers.writer.build_plan', {'return_value': self.plan}),
                ('apps.transfers.writer.audit_softech_write', {'new': audit_mock}),
                (RUN, {'new': run_mock})):
            p = mock.patch(target, **kw)
            p.start()
            self.addCleanup(p.stop)
        return run_mock, audit_mock

    def audits(self, action):
        return AuditLog.objects.filter(action=action, object_id=str(self.tr.pk)).count()

    def write(self):
        return W.write_transfer(self.tr, self.mgr)

    def test_wrong_database_refused_before_any_write(self):
        # audit T125-2: a sender host that is not the 170 database is refused before lookup and batch
        run, _audit = self.patches()
        with mock.patch('apps.transfers.writer.node_identity_error', return_value='wrong node'):
            kind, docnumber, reason, exc = W._attempt_on(self.conn, self.tr, self.mgr, W.write_key(self.tr))
        self.assertEqual((kind, docnumber, reason, exc), ('refused', None, 'wrong node', None))
        run.assert_not_called()

    def reload(self):
        self.tr.refresh_from_db()
        return self.tr

    def age(self, seconds):
        TransferRequest.objects.filter(pk=self.tr.pk).update(
            updated_at=timezone.now() - datetime.timedelta(seconds=seconds))

    # ── gate ──
    def test_switch_off_blocked_no_claim(self):
        run, _audit = self.patches()
        out = self.write()
        self.assertEqual((out.kind, out.detail), ('blocked', 'الإدخال المباشر غير مفعّل'))
        self.assertEqual(self.reload().status, 'packed')
        self.assertFalse(AuditLog.objects.filter(object_id=str(self.tr.pk), model_name='TransferRequest').exists())
        run.assert_not_called()

    # ── the happy path ──
    @SWITCH_ON
    def test_write_success_settles(self):
        run, audit = self.patches()
        out = self.write()
        self.assertEqual((out.kind, out.docnumber), ('written', 26200))
        self.assertEqual(out.detail, 'تم إدخال إذن الصرف رقم 26200 في سوفتك')
        tr = self.reload()
        self.assertEqual((tr.status, tr.erp_reference, tr.erp_match_status), ('sent_to_erp', '26200', 'pending'))
        self.assertEqual((tr.sent_to_erp_by, tr.write_key, tr.write_error), (self.mgr, f'TR{tr.pk}', ''))
        self.assertIsNotNone(tr.sent_to_erp_at)
        self.assertEqual(self.audits('transfer_write_claimed'), 1)
        self.assertEqual(self.audits('transfer_125_written'), 1)
        audit.assert_called_once()
        self.assertEqual(audit.call_args[0][0], 'transfer_125_write')
        self.assertEqual(audit.call_args[1]['outcome'], 'written')
        self.assertEqual(audit.call_args[1]['docnumber'], 26200)
        self.assertIn(f"vf2 = 'TR{tr.pk}'", run.call_args[0][1])
        self.assertEqual(run.call_args[1]['timeout'], W.DEADLINE_SECONDS)
        self.assertIn('commit tran', run.call_args[0][1].lower())
        self.assertTrue(tr.messages.filter(message='تم إدخال إذن الصرف رقم 26200 في سوفتك').exists())
        self.conn.close.assert_called()

    # ── lookup first ──
    @SWITCH_ON
    def test_lookup_hit_adopts_without_batch(self):
        run, audit = self.patches(lookup=[26188])
        out = self.write()
        self.assertEqual((out.kind, out.docnumber), ('adopted', 26188))
        self.assertEqual(out.detail, 'الإذن موجود بالفعل — رقم 26188')
        tr = self.reload()
        self.assertEqual((tr.status, tr.erp_reference, tr.erp_match_status), ('sent_to_erp', '26188', 'pending'))
        self.assertEqual(self.audits('transfer_125_adopted'), 1)
        run.assert_not_called()
        audit.assert_not_called()                     # no batch sent: no SOFTECH audit

    @SWITCH_ON
    def test_lookup_two_hits_failed(self):
        run, _audit = self.patches(lookup=[26188, 26189])
        out = self.write()
        self.assertEqual(out.kind, 'failed')
        tr = self.reload()
        self.assertEqual(tr.status, 'write_failed')
        self.assertEqual(tr.write_error, 'وُجد أكثر من إذن بنفس المفتاح — راجع سوفتك')
        self.assertEqual(self.audits('transfer_125_write_failed'), 1)
        run.assert_not_called()

    # ── live re-check ──
    @SWITCH_ON
    def test_recheck_short_reverts_to_approved(self):
        reason = 'الرصيد تغيّر: «صنف أول» — أعد التجهيز'
        run, _audit = self.patches(recheck=reason)
        out = self.write()
        self.assertEqual((out.kind, out.detail), ('refused', reason))
        tr = self.reload()
        self.assertEqual((tr.status, tr.write_error), ('approved', reason))
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.packed_qty, Decimal('3'))
        self.assertEqual(self.audits('transfer_125_write_refused'), 1)
        run.assert_not_called()

    # ── unclear ──
    @SWITCH_ON
    def test_exception_after_send_is_unclear(self):
        run, audit = self.patches(run_error=TimeoutError('10.0.0.170 timed out'))
        with self.assertLogs('apps.transfers.writer', 'WARNING'):
            out = self.write()
        self.assertEqual((out.kind, out.detail), ('unclear', 'نتيجة الإدخال غير مؤكدة — تحقق وأعد المحاولة'))
        tr = self.reload()
        self.assertEqual(tr.status, 'writing')
        self.assertTrue(tr.write_error.startswith('نتيجة الإدخال غير مؤكدة'))
        self.assertIn('TimeoutError', tr.write_error)
        self.assertNotIn('10.0.0.170', tr.write_error)
        self.assertEqual(self.audits('transfer_125_write_unclear'), 1)
        audit.assert_called_once()                    # the batch was sent: audited even though unclear
        self.assertEqual(audit.call_args[1]['outcome'], 'unclear')

    @SWITCH_ON
    def test_unclear_with_request_keeps_only_reference(self):
        """public_error shows an admin the raw text; the stored write_error keeps class + reference only."""
        self.patches(run_error=TimeoutError("10.0.0.170:5000 select * from stktransm"))
        from django.test import RequestFactory
        request = RequestFactory().post('/x/')
        request.user = self.adm.user
        with self.assertLogs('elrezeiky.errors', 'ERROR'), self.assertLogs('apps.transfers.writer', 'WARNING'):
            W.write_transfer(self.tr, self.mgr, request)
        err = self.reload().write_error
        self.assertRegex(err, r'TimeoutError — مرجع: [0-9a-f]{8}')
        self.assertNotIn('10.0.0.170', err)
        self.assertNotIn('stktransm', err)

    @SWITCH_ON
    def test_no_status_row_is_unclear_not_failed(self):
        self.patches(run=[])
        out = self.write()
        self.assertEqual(out.kind, 'unclear')
        self.assertEqual(self.reload().status, 'writing')

    @SWITCH_ON
    def test_sender_unreachable_is_unclear(self):
        run, _audit = self.patches(connect={'side_effect': W.SenderUnreachable('x')})
        with self.assertLogs('apps.transfers.writer', 'WARNING'):
            out = self.write()
        self.assertEqual((out.kind, out.detail), ('unclear', 'تعذّر الاتصال بخادم الفرع المصدر — أعد المحاولة'))
        self.assertEqual(self.reload().status, 'writing')
        run.assert_not_called()

    @SWITCH_ON
    def test_retry_guard_adopts_late_commit(self):
        run, _audit = self.patches(run_seq=[TimeoutError(), batch_sets(docnumber=26202, hdr=0, lines=0, verified=0,
                                                                   existing=26201, existing_count=1)])
        with self.assertLogs('apps.transfers.writer', 'WARNING'):
            first = self.write()
        self.assertEqual(first.kind, 'unclear')
        self.age(121)
        second = self.write()
        self.assertEqual((second.kind, second.docnumber), ('adopted', 26201))
        tr = self.reload()
        self.assertEqual((tr.status, tr.erp_reference), ('sent_to_erp', '26201'))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(self.audits('transfer_125_written'), 0)
        self.assertEqual(self.audits('transfer_125_adopted'), 1)

    # ── clean refusal ──
    @SWITCH_ON
    def test_clean_refusal_failed(self):
        _run, audit = self.patches(run=batch_sets(hdr=0, lines=0, err=2601, verified=0, existing_count=0))
        out = self.write()
        self.assertEqual(out.kind, 'failed')
        tr = self.reload()
        # M4: plain Arabic for the user; the technical counts only in the SOFTECH audit detail
        self.assertEqual((tr.status, tr.write_error), ('write_failed', W.MSG_NOT_SAVED))
        self.assertEqual(out.detail, W.MSG_NOT_SAVED)
        self.assertNotIn('err', tr.write_error)
        self.assertEqual(self.audits('transfer_125_write_failed'), 1)
        self.assertTrue(tr.messages.filter(message=W.MSG_NOT_SAVED).exists())
        self.assertFalse(tr.messages.filter(message__contains='err 2601').exists())
        self.assertIn('err 2601, header 0, lines 0', audit.call_args.kwargs['note'])

    # ── concurrency / repeat ──
    @SWITCH_ON
    def test_concurrent_retry_one_batch(self):
        import psycopg2
        s = connection.settings_dict
        other = psycopg2.connect(dbname=s['NAME'], user=s['USER'], password=s['PASSWORD'],
                                 host=s['HOST'] or None, port=s['PORT'] or None)
        try:
            with other.cursor() as cur:
                cur.execute('SELECT pg_advisory_lock(%s, %s)', [W.LOCK_NS, self.tr.pk])
            run, _audit = self.patches()
            out = self.write()
            self.assertEqual((out.kind, out.detail), ('blocked', 'جارٍ الإدخال بواسطة طلب آخر — انتظر لحظة'))
            self.assertEqual(self.reload().status, 'packed')
            run.assert_not_called()
        finally:
            with other.cursor() as cur:
                cur.execute('SELECT pg_advisory_unlock(%s, %s)', [W.LOCK_NS, self.tr.pk])
            other.close()

    @SWITCH_ON
    def test_lock_released_after_call(self):
        self.patches()
        self.write()
        with connection.cursor() as cur:
            cur.execute('SELECT count(*) FROM pg_locks WHERE locktype = %s AND classid = %s AND objid = %s '
                        'AND pid = pg_backend_pid()', ['advisory', W.LOCK_NS, self.tr.pk])
            self.assertEqual(cur.fetchone()[0], 0)

    @SWITCH_ON
    def test_retry_after_done_refused(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='sent_to_erp', erp_reference='26150')
        run, _audit = self.patches()
        out = self.write()
        self.assertEqual((out.kind, out.detail), ('blocked', 'تم الإدخال بالفعل — رقم 26150'))
        run.assert_not_called()

    @SWITCH_ON
    def test_writing_not_stale_blocked(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='writing')
        self.age(10)
        run, _audit = self.patches()
        out = self.write()
        self.assertEqual((out.kind, out.detail), ('blocked', 'جارٍ الإدخال بواسطة طلب آخر — انتظر لحظة'))
        self.assertEqual(self.reload().status, 'writing')
        run.assert_not_called()

    @SWITCH_ON
    def test_write_failed_retry_allowed(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='write_failed', write_error='err 1')
        self.patches()
        out = self.write()
        self.assertEqual(out.kind, 'written')
        self.assertEqual(self.reload().write_error, '')

    # ── defence in depth: the static direct conditions are re-checked before any claim ──
    def assert_blocked_untouched(self, out, detail, run):
        self.assertEqual((out.kind, out.detail), ('blocked', detail))
        self.assertEqual(self.reload().status, 'packed')
        self.assertEqual(self.audits('transfer_write_claimed'), 0)
        run.assert_not_called()

    @SWITCH_ON
    def test_write_refuses_hq_sender_blocked(self):
        self.hq.db_host = '10.0.0.100'
        self.hq.save()
        TransferRequest.objects.filter(pk=self.tr.pk).update(supplying_branch=self.hq)
        self.tr = TransferRequest.objects.get(pk=self.tr.pk)
        run, _audit = self.patches()
        self.assert_blocked_untouched(self.write(), 'الإدخال المباشر غير متاح من المركز الرئيسي — يُرسل بطلب ISR', run)

    @SWITCH_ON
    def test_write_refuses_no_reviewer_usercode_blocked(self):
        run, _audit = self.patches()
        no_user = 'ليس لديك كود مستخدم في سوفتك — لا يمكن اختيار الإدخال المباشر'
        self.mgr.softech_user_id = ''
        self.mgr.save()
        self.assert_blocked_untouched(self.write(), no_user, run)
        TransferRequest.objects.filter(pk=self.tr.pk).update(reviewed_by=None)
        self.tr = TransferRequest.objects.get(pk=self.tr.pk)
        self.assert_blocked_untouched(self.write(), no_user, run)

    @SWITCH_ON
    def test_writer_disabled_mid_flight_failed_not_audited_as_sent(self):
        run, audit = self.patches()
        # the switch flips off after write_transfer's gate: batch_sql (its own writer_allowed) refuses
        with mock.patch('config.writers.writer_allowed', return_value=False):
            out = self.write()
        self.assertEqual((out.kind, out.detail), ('failed', 'تعذّر الإدخال: الإدخال المباشر غير مفعّل'))
        tr = self.reload()
        self.assertEqual((tr.status, tr.write_error), ('write_failed', 'الإدخال المباشر غير مفعّل'))
        self.assertEqual(self.audits('transfer_125_write_failed'), 1)
        self.assertEqual(self.audits('transfer_125_write_unclear'), 0)
        audit.assert_not_called()                     # nothing was sent: no SOFTECH batch audit
        run.assert_not_called()

    # ── adopt_or_none (Task 5's resolve) ──
    def test_adopt_or_none(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='write_failed')
        self.patches(lookup_seq=[[], [26190]])
        self.assertIsNone(W.adopt_or_none(self.tr, self.mgr))
        self.assertEqual(self.reload().status, 'write_failed')
        out = W.adopt_or_none(self.tr, self.mgr)
        self.assertEqual((out.kind, out.docnumber), ('adopted', 26190))
        self.assertEqual((self.reload().status, self.tr.erp_reference), ('sent_to_erp', '26190'))

    def test_adopt_or_none_unreachable_raises(self):
        self.patches(connect={'side_effect': W.SenderUnreachable('x')})
        with self.assertRaises(W.SenderUnreachable):
            W.adopt_or_none(self.tr, self.mgr)

    # ── D1: the «written» notice has its own dedup key ──
    @SWITCH_ON
    def test_written_notice_not_swallowed_by_approve_notice(self):
        self.patches()
        with mock.patch('apps.transfers.views._notify') as notify:
            self.write()
        notify.assert_called_once()
        self.assertEqual(notify.call_args.kwargs['dedup_key'], f'transfer_written_{self.tr.pk}')
        self.assertNotEqual(notify.call_args.kwargs['dedup_key'], f'transfer_response_{self.tr.pk}')

    def test_notify_passes_dedup_key(self):
        from apps.transfers import views as V
        with mock.patch('apps.notifications.models.Notification.send_to_branch') as send:
            V._notify(self.tr, 't', 'b', 'transfer_response', branch=self.b150)
            V._notify(self.tr, 't', 'b', 'transfer_response', branch=self.b150, dedup_key='transfer_written_1')
        keys = [c.kwargs['dedup_key'] for c in send.call_args_list]
        self.assertEqual(keys, [f'transfer_response_{self.tr.pk}', 'transfer_written_1'])

    # ── resolve_case: the one shared state rule (views.resolve_write + serializer can_resolve_write) ──
    def test_resolve_case(self):
        t = self.tr
        self.assertEqual(W.resolve_case(t), W.RESOLVE_PACKED)          # packed + direct, switch off
        with SWITCH_ON:
            self.assertEqual(W.resolve_case(t), '')                    # gate open: the writer goes on
            self.b170.db_host = ''
            self.assertEqual(W.resolve_case(t), W.RESOLVE_PACKED)      # gate refuses (no own host)
            self.b170.db_host = '10.0.0.170'
        t.status, t.write_error = 'approved', ''
        self.assertEqual(W.resolve_case(t), '')
        t.write_error = 'الرصيد تغيّر'
        self.assertEqual(W.resolve_case(t), W.RESOLVE_REFUSED)
        t.vehicle = 'manual'
        self.assertEqual(W.resolve_case(t), '')
        t.vehicle, t.status = 'direct', 'write_failed'
        self.assertEqual(W.resolve_case(t), W.RESOLVE_STUCK)
        t.status, t.updated_at = 'writing', timezone.now()
        self.assertEqual(W.resolve_case(t), '')
        t.updated_at = timezone.now() - datetime.timedelta(seconds=W.STALE_SECONDS + 5)
        self.assertEqual(W.resolve_case(t), W.RESOLVE_STUCK)

    # ── retry_case: when «تحقق وأعد المحاولة» applies (serializer can_retry_write) ──
    def test_retry_case(self):
        t = self.tr                                                    # packed + direct
        self.assertFalse(W.retry_case(t))                              # switch off: the way out, not a retry
        with SWITCH_ON:
            self.assertTrue(W.retry_case(t))                           # gate open, never claimed (pack-time busy)
            self.assertEqual(W.resolve_case(t), '')                    # never both
            self.b170.db_host = ''
            self.assertFalse(W.retry_case(t))                          # gate refuses → resolve_case's
            self.b170.db_host = '10.0.0.170'
            t.vehicle = 'manual'
            self.assertFalse(W.retry_case(t))
            t.vehicle, t.status = 'direct', 'approved'
            self.assertFalse(W.retry_case(t))
        t.status = 'write_failed'
        self.assertTrue(W.retry_case(t))
        t.status, t.updated_at = 'writing', timezone.now()
        self.assertFalse(W.retry_case(t))                              # a live attempt: wait
        t.updated_at = timezone.now() - datetime.timedelta(seconds=W.STALE_SECONDS + 5)
        self.assertTrue(W.retry_case(t))

    # ── D2: a failed preview read is logged ──
    def test_preview_read_failure_logged(self):
        with mock.patch('apps.transfers.writer.connect_sender', return_value=self.conn), \
                mock.patch('apps.transfers.writer.build_plan',
                           side_effect=RuntimeError('JZ006 host 10.0.0.170 select * from stkbal')), \
                self.assertLogs('apps.transfers.writer', level='ERROR') as logs:
            with self.assertRaises(W.SenderUnreachable):
                W.preview(self.tr, self.mgr.user)
        out = '\n'.join(logs.output)
        self.assertIn(f'TR{self.tr.pk}', logs.output[0])
        self.assertIn('RuntimeError', out)                             # the type …
        self.assertIn('writer.py', out)                                # … and where (frames only)
        self.assertNotIn('10.0.0.170', out)                            # never the exception text
        self.assertNotIn('stkbal', out)

    # ── flags and choices ──
    def test_guards_built_flag(self):
        self.assertIs(W125.S2_GUARDS_BUILT, True)

    def test_new_audit_choices(self):
        choices = dict(AuditLog.ACTION_CHOICES)
        expected = {
            'transfer_write_claimed': 'تحويل — بدء الإدخال في سوفتك',
            'transfer_125_written': 'تحويل — إدخال إذن صرف في سوفتك',
            'transfer_125_adopted': 'تحويل — اعتماد إذن صرف موجود',
            'transfer_125_write_failed': 'تحويل — تعذّر إدخال إذن الصرف',
            'transfer_125_write_unclear': 'تحويل — نتيجة الإدخال غير مؤكدة',
            'transfer_125_write_refused': 'تحويل — رُفض الإدخال (الرصيد تغيّر)',
            'transfer_write_to_manual': 'تحويل — تحويل إلى إدخال يدوي',
        }
        for key, label in expected.items():
            self.assertEqual(choices.get(key), label, key)

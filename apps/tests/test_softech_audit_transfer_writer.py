"""SOFTECH logic audit 2026-12-16, task 2 — the direct doc-125 writer.

T125-1 lots checked only for items SOFTECH keeps lots for (items.itemexpiry = '1', with a date) ·
T125-3 a lot is matched on store + item + expiry, never batchno · T125-4 the batch refuses when the
stkbal cost moved since the plan · T125-5 the same transfer is never posted by the RPA robot AND directly.
No SOFTECH connection (select_rows / the batch runner are patched).
"""
import datetime
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from apps.rpa import dispatch
from apps.rpa.models import RpaDocument, RpaJob, RpaLine
from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_hq
from apps.tests.test_rpa_agent_api import FIND, ON, _World
from apps.tests.test_transfer_s2_writer import SEL, FakeRows, batch_sets
from apps.transfers import writer as W
from apps.transfers import writer_125 as W125
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem

from django.test import SimpleTestCase, TestCase, override_settings

D = datetime.date


class _Base(wf.WorkflowBase):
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

    def lot(self, packed='3', expiry=D(2027, 1, 31), batch=''):
        return TransferLot.objects.create(line=self.line, expiry=expiry, storecode='170', batch=batch,
                                          qty=Decimal(packed), unit='pack', packed_qty=Decimal(packed))

    def rows(self, itemexpiry='1', nowqty='10', lots=()):
        return FakeRows(items=[{'itemexpiry': itemexpiry, 'itemsaleprice': 12, 'itemsalestax': 0,
                                'itemcostprice': 8, 'packqty': 1}],
                        stkbal=[{'nowqty': nowqty, 'nowcostprice': '7.5'}],
                        expiry=[{'itemexpirydate': datetime.datetime.fromisoformat(d), 'itemqty': q, 'batchno': b}
                                for d, q, b in lots])


class RecheckLotTests(_Base):
    def test_non_expiry_item_needs_no_lot(self):
        # T125-1: itemexpiry '0' → tr_stktrans never calls sp_expirytrans → only stkbal counts
        self.lot('3')
        fake = self.rows(itemexpiry='0', lots=())
        with mock.patch(SEL, fake):
            self.assertEqual(W.recheck(object(), self.tr), '')
        self.assertFalse(any('stkbalexpiry' in sql.lower() for sql, _ in fake.calls))

    def test_non_expiry_item_still_needs_stock(self):
        self.lot('3')
        with mock.patch(SEL, self.rows(itemexpiry='0', nowqty='2')):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')

    def test_unknown_expiry_flag_is_not_a_lot_item(self):
        self.lot('3')
        with mock.patch(SEL, self.rows(itemexpiry=None, lots=())):
            self.assertEqual(W.recheck(object(), self.tr), '')

    def test_lot_matched_on_expiry_not_batch(self):
        # T125-3: stkbalexpiry is keyed store + item + expiry; our batch text never decides
        self.lot('3', batch='B1')
        with mock.patch(SEL, self.rows(lots=(('2027-01-31', '5', 'OTHER'),))):
            self.assertEqual(W.recheck(object(), self.tr), '')

    def test_expiry_item_lot_short_still_refused(self):
        self.lot('3')
        with mock.patch(SEL, self.rows(lots=(('2027-01-31', '2', ''), ('2028-01-31', '9', '')))):
            self.assertEqual(W.recheck(object(), self.tr), 'الرصيد تغيّر: «صنف أول» — أعد التجهيز')


def _plan(costs=(('88792', '187.5749'), ('130983', '9.1'), ('88792', '187.5749'))):
    lines = [W125.Doc125Line(itemcode=c, qty=Decimal('1'), unit='pack', packqty=1, expiry=D(2028, 12, 31),
                             stock_before=Decimal('5'), cost=Decimal(v), saleprice=Decimal('230'),
                             saletax=Decimal('0'), listcost=Decimal('202.4'))
             for c, v in costs]
    return W125.Doc125Plan(branchcode='150', storecode='150', to_branchcode='170', to_storecode='170',
                           usercode='1509', lines=lines, reference='TR42')


class CostDriftTests(SimpleTestCase):
    """T125-4: read-only guard — no new write, so no switch."""

    def test_batch_checks_the_cost_before_any_insert(self):
        low = W125.batch_sql(_plan(), commit=False).lower()
        drift = [ln for ln in low.splitlines() if ln.startswith('select @drift = count(*) from stkbal')]
        self.assertEqual(len(drift), 1)
        self.assertIn("(itemcode = '130983' and nowcostprice <> 9.1000) or (itemcode = '88792' and "
                      "nowcostprice <> 187.5749)", drift[0])
        self.assertNotIn('update stkbal', low)
        self.assertLess(low.index('select @drift = count(*)'), low.index('insert into stktransm'))
        for ln in [ln for ln in low.splitlines() if 'insert into' in ln]:
            self.assertIn('@drift = 0', ln.split('insert into')[0])
        self.assertIn('isnull(@drift, 0) as cost_drift', low)

    def test_status_row_reports_drift(self):
        sets = [{'cols': [], 'rows': []}] * len(W125.CAPTURE_SETS) + [
            {'cols': ['docnumber', 'hdr', 'lines', 'err', 'verified', 'existing', 'existing_count',
                      'guard_again', 'cost_drift'], 'rows': [['26200', '0', '0', '0', '0', '0', '0', '-1', '1']]}]
        with mock.patch.object(W125, '_run_sets', return_value=sets), mock.patch.object(W125, '_safety_rollback'):
            res = W125._write_tx(object(), _plan(), commit=False)
        self.assertEqual(res['cost_drift'], 1)
        self.assertFalse(res['committed'])

    def test_classify_drift_is_a_clean_failure(self):
        res = {'capture': {'header': []}, 'committed': False, 'existing_count': 0, 'cost_drift': 2}
        self.assertEqual(W._classify(res), ('failed', None, W.MSG_COST_CHANGED))
        res['cost_drift'] = 0
        self.assertEqual(W._classify(res), ('failed', None, W.MSG_NOT_SAVED))


@override_settings(**ON)
class RpaCrossCheckTests(_World, TestCase):
    """T125-5: a transfer is posted by the robot or by the direct writer — never both."""

    def setUp(self):
        self.build_world('XC')
        from apps.tests.factories import make_item
        self.item = make_item('صنف', '52')
        self.tr = TransferRequest.objects.create(requesting_branch=self.dst, supplying_branch=self.src,
                                                 created_by=self.staff, reviewed_by=self.staff,
                                                 status='writing', vehicle='direct')
        line = TransferRequestItem.objects.create(request=self.tr, item=self.item, quantity=Decimal('2'))
        TransferLot.objects.create(line=line, expiry=D(2027, 5, 1), storecode=self.src.softech_branch_id,
                                   qty=Decimal('2'), unit='pack', packed_qty=Decimal('2'))
        p = mock.patch(FIND, return_value=None)
        self.find = p.start()
        self.addCleanup(p.stop)

    # direct side
    def test_rpa_twin_found_for_a_live_robot_document(self):
        doc = self.make_doc(dry_run=False)
        self.assertEqual(W.rpa_twin(self.tr), doc.reference)

    def test_dry_run_or_other_quantity_is_not_a_twin(self):
        self.make_doc(dry_run=True)
        self.assertEqual(W.rpa_twin(self.tr), '')
        doc = self.make_doc(dry_run=False)
        RpaLine.objects.filter(document=doc).update(qty=Decimal('3'))
        self.assertEqual(W.rpa_twin(self.tr), '')

    def test_cancelled_robot_document_is_not_a_twin(self):
        self.make_doc(dry_run=False, status='cancelled')
        self.assertEqual(W.rpa_twin(self.tr), '')

    def test_write_transfer_refuses_before_the_lock(self):
        doc = self.make_doc(dry_run=False)
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='packed')
        self.tr.refresh_from_db()
        with mock.patch('apps.transfers.writer.writer_allowed', return_value=True), \
                mock.patch('apps.transfers.writer.direct_refusal', return_value=''), \
                mock.patch('apps.transfers.writer._try_lock') as lock:
            out = W.write_transfer(self.tr, self.staff)
        self.assertEqual(out.kind, 'blocked')
        self.assertIn(doc.reference, out.detail)
        lock.assert_not_called()

    # robot side
    def test_direct_twin_for_the_robot(self):
        doc = self.make_doc(dry_run=False)
        self.assertEqual(W.direct_twin_for_rpa(doc), self.tr.request_number)
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='sent_to_erp',
                                                             sent_to_erp_at=timezone.now() - datetime.timedelta(days=30))
        self.assertEqual(W.direct_twin_for_rpa(doc), '')            # written long before the robot job

    def test_claim_sends_the_twin_to_a_person(self):
        dev, _ = self.device()
        doc = self.make_doc(dry_run=False)
        self.assertIsNone(dispatch.claim_next(dev))
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'needs_person')
        self.assertIn(self.tr.request_number, doc.needs_person_reason)
        self.find.assert_not_called()

    def test_dry_run_job_is_not_checked(self):
        dev, _ = self.device()
        doc = self.make_doc(dry_run=True)
        claim = dispatch.claim_next(dev)
        self.assertEqual(claim.document.pk, doc.pk)

    # fix round 1 (review 2026-12-16): no mutual block, truthful robot reason, manual reachable, completed seen
    def _packed(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='packed')
        self.tr.refresh_from_db()

    def _write(self):
        with mock.patch('apps.transfers.writer.writer_allowed', return_value=True), \
                mock.patch('apps.transfers.writer.direct_refusal', return_value=''), \
                mock.patch('apps.transfers.writer._try_lock', return_value=False):
            return W.write_transfer(self.tr, self.staff)

    def test_packed_with_robot_twin_messages_manual_and_no_deadlock(self):
        self._packed()
        doc = self.make_doc(dry_run=False)
        out = self._write()
        self.assertEqual(out.detail, W.REFUSE_RPA_TWIN.format(ref=doc.reference))
        with mock.patch('apps.transfers.writer.writer_allowed', return_value=True), \
                mock.patch('apps.transfers.writer.direct_refusal', return_value=''):
            self.assertEqual(W.resolve_case(self.tr), W.RESOLVE_PACKED)     # «حوّل إلى إدخال يدوي» reachable
            self.assertFalse(W.retry_case(self.tr))
        dev, _ = self.device()
        self.assertIsNone(dispatch.claim_next(dev))
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'needs_person')
        self.assertEqual(doc.needs_person_reason, W.RPA_TWIN_DIRECT_WAITING.format(ref=self.tr.request_number))
        self.assertNotIn('لن يكتبه', doc.needs_person_reason)            # nothing was sent: never «already sent»
        # the document the robot parked for this transfer no longer blocks the direct side
        self.assertEqual(W.rpa_twin(self.tr), '')
        self.assertEqual(self._write().detail, W.MSG_BUSY)                # went past the twin check to the lock
        with mock.patch('apps.transfers.writer.writer_allowed', return_value=True), \
                mock.patch('apps.transfers.writer.direct_refusal', return_value=''):
            self.assertEqual(W.resolve_case(self.tr), '')

    def test_parked_for_another_transfer_still_counts(self):
        self._packed()
        doc = self.make_doc(dry_run=False, status='needs_person')
        RpaDocument.objects.filter(pk=doc.pk).update(needs_person_reason='نفس الإذن (TR999999) ...')
        self.assertEqual(W.rpa_twin(self.tr), doc.reference)

    def test_posted_robot_twin_says_check_softech(self):
        self._packed()
        doc = self.make_doc(dry_run=False, status='posted')
        self.assertEqual(self._write().detail, W.REFUSE_RPA_POSTED.format(ref=doc.reference))

    def test_robot_posted_shortly_before_an_older_transfer_is_seen(self):
        self._packed()
        doc = self.make_doc(dry_run=False, status='posted')
        RpaJob.objects.filter(pk=doc.job_id).update(created_at=self.tr.created_at - datetime.timedelta(days=1))
        self.assertEqual(W.rpa_twin(self.tr), doc.reference)
        RpaJob.objects.filter(pk=doc.job_id).update(created_at=self.tr.created_at - datetime.timedelta(days=10))
        self.assertEqual(W.rpa_twin(self.tr), '')
        pending = self.make_doc(dry_run=False)                        # not typed yet: only after the transfer
        RpaJob.objects.filter(pk=pending.job_id).update(created_at=self.tr.created_at - datetime.timedelta(days=1))
        self.assertEqual(W.rpa_twin(self.tr), '')

    def test_writing_direct_twin_says_already_sent(self):
        doc = self.make_doc(dry_run=False)                            # setUp transfer is `writing`
        self.assertEqual(W.direct_twin_reason(doc), W.RPA_TWIN_FOR_DIRECT.format(ref=self.tr.request_number))

    def test_completed_direct_transfer_refuses_the_robot(self):
        TransferRequest.objects.filter(pk=self.tr.pk).update(status='completed', sent_to_erp_at=timezone.now())
        dev, _ = self.device()
        doc = self.make_doc(dry_run=False)
        self.assertIsNone(dispatch.claim_next(dev))
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'needs_person')
        self.assertEqual(doc.needs_person_reason, W.RPA_TWIN_FOR_DIRECT.format(ref=self.tr.request_number))
        self.find.assert_not_called()
        TransferRequest.objects.filter(pk=self.tr.pk).update(sent_to_erp_at=timezone.now() - datetime.timedelta(days=30))
        self.assertEqual(W.direct_twin_for_rpa(doc), '')

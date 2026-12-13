"""S3 task 3: the robot gate, the job queued at pack, and the routes kept apart. SOFTECH is never contacted."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.utils import timezone

from apps.audit.models import AuditLog
from apps.branches.models import HQNotConfigured
from apps.rpa.auth import issue_branch_device
from apps.rpa.models import RpaDocument, RpaJob, RpaRecipe, RpaScreen
from apps.rpa.verifier import branch_lookup_problem
from apps.tests import test_transfer_workflow as wf
from apps.tests.factories import make_branch, make_hq
from apps.transfers import robot, writer as W
from apps.transfers.models import TransferLot, TransferRequest

SWITCH = 'apps.transfers.robot.writer_allowed'
DIRECT_SWITCH = 'apps.transfers.writer.writer_allowed'
CONNECT = 'apps.transfers.writer.connect_sender'
LIVE, _live, _url = wf.LIVE, wf._live, wf._url
D = date


def _cell(kind='field', **kw):
    return dict({'kind': kind}, **kw)


class _Gate(wf.WorkflowBase):
    """A transfer sender 170 → receiver 150, an RPA screen, and helpers; every gate piece is built per test."""

    def setUp(self):
        super().setUp()
        make_hq('100', testcase=self)
        self.b170.db_host = '10.0.0.170'
        self.b170.save()
        sw = mock.patch(SWITCH, return_value=True)
        self.switch = sw.start()
        self.addCleanup(sw.stop)

    def make_screen(self, enabled=True, live=True):
        screen, _ = RpaScreen.objects.get_or_create(key='issue_125', defaults={'title_ar': 'إذن صرف'})
        screen.enabled, screen.live = enabled, live
        screen.save()
        self.screen = screen
        return screen

    def make_recipe(self, **kw):
        fields = dict(screen=self.screen, version=RpaRecipe.objects.filter(screen=self.screen).count() + 1,
                      status='approved', created_by=self.adm, window_title='إذن صرف',
                      ref_cells=[_cell(field='reference')], save_keys=[_cell('keys', keys=r'\{F10}')])
        fields.update(kw)
        return RpaRecipe.objects.create(**fields)

    def make_device(self, label='جهاز 170'):
        return issue_branch_device(branch=self.b170, label=label, created_by=self.adm)[0]

    def ready(self):
        self.make_screen()
        self.recipe = self.make_recipe()
        self.device = self.make_device()

    def approve(self, vehicle='robot', client=None):
        body = dict(self.all_lines(), vehicle=vehicle)
        with mock.patch(LIVE, return_value=_live()):
            return (client or self.mgr_c).post(_url(self.tr.id, 'approve'), body, format='json')

    def pack_body(self, a='3', b='2'):
        return {'lines': [{'item_id': self.i1.id, 'packed_quantity': a},
                          {'item_id': self.i2.id, 'packed_quantity': b}]}

    def approved_robot(self):
        self.ready()
        self.tr = self.pending()
        r = self.approve()
        self.assertEqual(r.status_code, 200, r.content)
        self.tr.refresh_from_db()
        return self.tr


class GateTests(_Gate):
    def setUp(self):
        super().setUp()
        self.tr = self.pending()

    def test_gate_reasons_in_order(self):
        tr = self.tr
        self.switch.return_value = False
        self.assertEqual(robot.robot_refusal(tr), 'إدخال الروبوت غير مفعّل')
        self.switch.return_value = True

        self.assertEqual(robot.robot_refusal(tr), 'شاشة إذن الصرف غير مفعّلة للروبوت')     # no screen row yet
        self.make_screen(enabled=False, live=False)
        self.assertEqual(robot.robot_refusal(tr), 'شاشة إذن الصرف غير مفعّلة للروبوت')
        self.make_screen(enabled=True, live=False)
        self.assertEqual(robot.robot_refusal(tr), 'شاشة إذن الصرف غير مفعّلة للروبوت')
        self.make_screen(enabled=True, live=True)

        recipe_text = 'لا توجد وصفة معتمدة لإذن الصرف بمفاتيح الحفظ والمرجع'
        self.assertEqual(robot.robot_refusal(tr), recipe_text)                            # none at all
        self.make_recipe(status='draft')
        self.assertEqual(robot.robot_refusal(tr), recipe_text)                            # only a draft
        self.make_recipe(save_keys=[])
        self.assertEqual(robot.robot_refusal(tr), recipe_text)                            # newest has no save keys
        RpaRecipe.objects.all().delete()
        self.make_recipe(ref_cells=[])
        self.assertEqual(robot.robot_refusal(tr), recipe_text)                            # no reference cells
        RpaRecipe.objects.all().delete()
        self.make_recipe()

        b110 = make_branch('فرع 110', '110')
        tr.supplying_branch = b110
        self.assertEqual(robot.robot_refusal(tr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
        tr.supplying_branch, tr.requesting_branch = self.b170, b110
        self.assertEqual(robot.robot_refusal(tr), 'الفرع 110 مغلق — لا تحويل منه أو إليه')
        tr.requesting_branch = self.b150

        tr.supplying_branch = make_hq('100')
        self.assertEqual(robot.robot_refusal(tr), 'الروبوت غير متاح من المركز الرئيسي')
        tr.supplying_branch = self.b170
        with mock.patch('apps.branches.models.hq_code', side_effect=HQNotConfigured('x')):
            self.assertEqual(robot.robot_refusal(tr), 'الروبوت غير متاح من المركز الرئيسي')

        self.b170.softech_branch_id = ''                      # in memory only
        problem = branch_lookup_problem(self.b170)
        self.assertTrue(problem)
        self.assertEqual(robot.robot_refusal(tr), problem)
        self.b170.softech_branch_id = '170'

        self.assertEqual(robot.robot_refusal(tr), 'لا يوجد جهاز روبوت مسجّل لهذا الفرع')
        dev = self.make_device()
        dev.revoked_at = timezone.now()
        dev.save()
        self.assertEqual(robot.robot_refusal(tr), 'لا يوجد جهاز روبوت مسجّل لهذا الفرع')   # revoked does not count
        self.make_device('جهاز ثان')

        strip_text = 'أصناف بالشريط — غير متاحة بالروبوت بعد، استخدم الإدخال اليدوي'
        lot = TransferLot.objects.filter(line__request=tr).first()
        lot.unit = 'strip'
        lot.save()
        self.assertEqual(robot.robot_refusal(tr), strip_text)                             # before packing: any strip lot
        tr.status = 'packed'
        lot.packed_qty = Decimal('0')
        lot.save()
        self.assertEqual(robot.robot_refusal(tr), '')                                      # packed: only packed strips count
        lot.packed_qty = Decimal('1')
        lot.save()
        self.assertEqual(robot.robot_refusal(tr), strip_text)
        lot.unit = 'pack'
        lot.save()
        self.assertEqual(robot.robot_refusal(tr), '')

    def test_branch_devices_active_only_by_label(self):
        self.make_screen()
        a, b = self.make_device('ب'), self.make_device('أ')
        a.revoked_at = timezone.now()
        a.save()
        other = issue_branch_device(branch=self.b150, label='آخر', created_by=self.adm)[0]
        self.assertEqual(list(robot.branch_devices(self.b170.pk)), [b])
        self.assertEqual(list(robot.branch_devices(self.b150.pk)), [other])

    def test_detail_flags(self):
        self.ready()
        r = self.mgr_c.get(_url(self.tr.id)).json()
        self.assertTrue(r['robot_available'])
        self.assertEqual(r['robot_refusal'], '')
        self.switch.return_value = False
        r = self.mgr_c.get(_url(self.tr.id)).json()
        self.assertFalse(r['robot_available'])
        self.assertEqual(r['robot_refusal'], 'إدخال الروبوت غير مفعّل')
        rows = self.mgr_c.get('/api/transfers/').json()
        rows = rows['results'] if isinstance(rows, dict) else rows
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn('robot_available', row)
            self.assertNotIn('robot_refusal', row)


class ApproveTests(_Gate):
    def test_approve_robot_accepted_without_approver_code(self):
        self.ready()
        self.tr = self.pending()
        self.assertEqual(self.mgr.softech_user_id or '', '')
        r = self.approve()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['vehicle'], 'robot')
        self.tr.refresh_from_db()
        self.assertEqual((self.tr.status, self.tr.vehicle), ('approved', 'robot'))

    def test_approve_robot_refused_with_reason(self):
        self.ready()
        self.tr = self.pending()
        self.switch.return_value = False
        r = self.approve()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'إدخال الروبوت غير مفعّل')
        self.tr.refresh_from_db()
        self.assertEqual((self.tr.status, self.tr.vehicle), ('pending', ''))


class PackTests(_Gate):
    def split_lots(self):
        """item 1: lot A (1 pack) + lot B same expiry other batch (2 packs) + a later lot C that packs nothing."""
        line = self.tr.items.get(item=self.i1)
        a = line.lots.get()
        a.qty = Decimal('1')
        a.batch = 'A'
        a.save()
        TransferLot.objects.create(line=line, expiry=a.expiry, storecode=a.storecode, batch='B', qty=Decimal('2'))
        TransferLot.objects.create(line=line, expiry=D(2029, 1, 31), storecode=a.storecode, batch='C', qty=Decimal('1'))
        return a.expiry

    def test_pack_robot_creates_job(self):
        self.approved_robot()
        expiry = self.split_lots()
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.tr.refresh_from_db()
        self.assertEqual((self.tr.status, self.tr.write_error), ('packed', ''))
        job = RpaJob.objects.get(transfer=self.tr)
        self.assertEqual((job.source_kind, job.source_ref, job.status, job.dry_run),
                         ('reshuffle', f'TR{self.tr.pk}', 'approved', False))
        self.assertEqual((job.branch_id, job.target_branch_id), (self.b170.id, self.b150.id))
        self.assertEqual(job.store_code, '170')
        self.assertEqual((job.created_by_id, job.approved_by_id), (self.pk_p.id, self.mgr.id))
        self.assertEqual(job.recipe_id, self.recipe.id)
        self.assertEqual(job.screen_id, self.screen.id)
        self.assertIsNotNone(job.approved_at)
        doc = job.documents.get()
        self.assertEqual((doc.status, doc.seq), ('approved', 1))
        lines = {(ln.itemcode, ln.expiry): ln.qty for ln in doc.lines.all()}
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[(str(self.i1.softech_id), expiry)], Decimal('3'))      # A + B merged, C skipped
        self.assertEqual(sum(lines.values()), Decimal('5'))
        self.assertTrue(AuditLog.objects.filter(action='transfer_robot_queued', object_id=str(self.tr.pk)).exists())
        self.assertIsNone(r.json()['write'])

    def test_pack_robot_gate_refused_still_packs(self):
        self.approved_robot()
        self.device.revoked_at = timezone.now()
        self.device.save()
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.tr.refresh_from_db()
        self.assertEqual(self.tr.status, 'packed')
        self.assertEqual(self.tr.write_error, 'لا يوجد جهاز روبوت مسجّل لهذا الفرع')
        self.assertFalse(RpaJob.objects.filter(transfer=self.tr).exists())
        self.assertFalse(AuditLog.objects.filter(action='transfer_robot_queued').exists())

    def test_pack_all_zero_robot_makes_no_job(self):
        self.approved_robot()
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body('0', '0'), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'cancelled')
        self.assertFalse(RpaJob.objects.filter(transfer=self.tr).exists())

    def test_pack_manual_makes_no_job(self):
        self.ready()
        self.tr = self.approved()
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(RpaJob.objects.exists())

    def test_document_row_untouched_by_a_second_pack_attempt(self):
        self.approved_robot()
        self.assertEqual(self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json').status_code, 200)
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(RpaJob.objects.filter(transfer=self.tr).count(), 1)
        self.assertEqual(RpaDocument.objects.filter(job__transfer=self.tr).count(), 1)


class RouteSeparationTests(_Gate):
    def packed_robot(self):
        self.approved_robot()
        r = self.pk_c.post(_url(self.tr.id, 'pack'), self.pack_body(), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.tr.refresh_from_db()
        return self.tr

    def test_write_transfer_refuses_robot_vehicle(self):
        tr = self.packed_robot()
        with mock.patch(DIRECT_SWITCH, return_value=True), mock.patch(CONNECT) as conn:
            out = W.write_transfer(tr, self.pk_p)
        self.assertEqual(out.kind, 'blocked')
        self.assertEqual(out.detail, W.MSG_NOT_WRITABLE)
        conn.assert_not_called()
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'packed')

    def test_retry_write_endpoint_refuses_robot_vehicle(self):
        tr = self.packed_robot()
        with mock.patch(DIRECT_SWITCH, return_value=True), mock.patch(CONNECT) as conn:
            r = self.pk_c.post(_url(tr.id, 'retry-write'))
        self.assertEqual(r.status_code, 400)
        conn.assert_not_called()

    def test_send_to_erp_refused_for_robot(self):
        tr = self.packed_robot()
        r = self.pk_c.post(_url(tr.id, 'send-to-erp'), {'erp_reference': '1'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['detail'], 'يجب اعتماد الطلب أولاً قبل الإرسال للـ ERP')
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'packed')

    def test_send_to_erp_refused_for_direct(self):
        tr = self.packed_robot()
        TransferRequest.objects.filter(pk=tr.pk).update(vehicle='direct')
        r = self.pk_c.post(_url(tr.id, 'send-to-erp'), {'erp_reference': '1'}, format='json')
        self.assertEqual(r.status_code, 400)
        tr.refresh_from_db()
        self.assertEqual(tr.status, 'packed')

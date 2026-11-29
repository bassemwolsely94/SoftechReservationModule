"""Transfer record: prepare/pack fields, lot lines and the new statuses."""
import datetime

from django.test import TestCase
from rest_framework.test import APIClient

from apps.tests.factories import make_admin, make_branch, make_branch2, make_item
from apps.transfers.models import (
    TransferLot, TransferRequest, TransferRequestItem, _STATUS_COLORS, _STATUS_LABELS,
)


class TransferRecordTests(TestCase):
    def setUp(self):
        self.b1 = make_branch('فرع طالب', 'R01')
        self.b2 = make_branch2('فرع مصدر', 'R02')
        self.item = make_item()
        self.tr = TransferRequest.objects.create(
            requesting_branch=self.b1, supplying_branch=self.b2, status='approved')

    def test_new_statuses_have_labels_and_colours(self):
        self.assertEqual(_STATUS_LABELS['packed'], 'تم التجهيز')
        self.assertEqual(_STATUS_LABELS['writing'], 'جارٍ الإدخال في سوفتك')
        self.assertEqual(_STATUS_LABELS['write_failed'], 'تعذّر الإدخال — يحتاج شخصاً')
        for s in ('packed', 'writing', 'write_failed'):
            self.assertIn(s, _STATUS_COLORS)

    def test_can_send_to_erp_packed_manual_or_legacy(self):
        tr = self.tr
        self.assertTrue(tr.can_send_to_erp)  # legacy: approved, no vehicle
        tr.vehicle = 'manual'
        self.assertFalse(tr.can_send_to_erp)  # approved + vehicle must pack first
        tr.status = 'packed'
        self.assertTrue(tr.can_send_to_erp)
        tr.vehicle = 'direct'
        self.assertFalse(tr.can_send_to_erp)
        tr.status = 'pending'
        tr.vehicle = ''
        self.assertFalse(tr.can_send_to_erp)

    def test_can_pack_only_approved_with_vehicle(self):
        tr = self.tr
        self.assertFalse(tr.can_pack)
        tr.vehicle = 'robot'
        self.assertTrue(tr.can_pack)
        tr.status = 'pending'
        self.assertFalse(tr.can_pack)

    def test_lot_rows_cascade_with_line(self):
        line = TransferRequestItem.objects.create(request=self.tr, item=self.item, quantity=5)
        TransferLot.objects.create(
            line=line, expiry=datetime.date(2027, 6, 30), storecode='S1', qty=3)
        TransferLot.objects.create(
            line=line, expiry=datetime.date(2027, 9, 30), storecode='S1', qty=2, unit='strip')
        self.assertEqual(line.lots.count(), 2)
        self.assertEqual(line.lots.first().unit, 'pack')
        line.delete()
        self.assertEqual(TransferLot.objects.count(), 0)

    def test_detail_serializer_exposes_preparer_and_packer_names(self):
        user, profile, _ = make_admin()
        user.first_name, user.last_name = 'Carol', 'Smith'
        user.save()
        client = APIClient()
        client.force_authenticate(user)
        data = client.get(f'/api/transfers/{self.tr.id}/').data
        self.assertIsNone(data['prepared_by_name'])
        self.assertIsNone(data['packed_by_name'])
        self.tr.prepared_by = profile
        self.tr.packed_by = profile
        self.tr.save()
        data = client.get(f'/api/transfers/{self.tr.id}/').data
        self.assertEqual(data['prepared_by_name'], profile.full_name)
        self.assertEqual(data['packed_by_name'], profile.full_name)
        self.assertIn('Carol', data['prepared_by_name'])

    def test_detail_serializer_exposes_lots_and_vehicle(self):
        self.tr.vehicle = 'manual'
        self.tr.source_kind = 'request'
        self.tr.save()
        line = TransferRequestItem.objects.create(request=self.tr, item=self.item, quantity=5)
        TransferLot.objects.create(
            line=line, expiry=datetime.date(2027, 6, 30), storecode='S1', batch='B7', qty=5)
        user, _, _ = make_admin()
        client = APIClient()
        client.force_authenticate(user)
        data = client.get(f'/api/transfers/{self.tr.id}/').data
        self.assertEqual(data['vehicle'], 'manual')
        self.assertEqual(data['source_kind'], 'request')
        self.assertTrue(data['can_pack'])
        lots = data['items'][0]['lots']
        self.assertEqual(len(lots), 1)
        self.assertEqual(lots[0]['batch'], 'B7')
        self.assertEqual(lots[0]['storecode'], 'S1')

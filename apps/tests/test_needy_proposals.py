"""Needy-branch proposals: open-claims helpers (what is already on its way / already promised)."""
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.purchasing import needy_proposals as np_
from apps.purchasing.models import IsrPush
from apps.tests.factories import make_branch, make_item, make_user
from apps.transfers.models import TransferRequest, TransferRequestItem


def _push(src, dest, codes, *, status='proposed', kind='hq_to_branch', qty=3, pushed_at=None):
    return IsrPush.objects.create(
        branchcode=src, dest_branchcode=dest, kind=kind, status=status, pushed_at=pushed_at,
        lines_snapshot=[{'itemcode': c, 'itemqty': qty} for c in codes])


class OpenClaimsTests(TestCase):
    def setUp(self):
        self.b140 = make_branch('فرع 140', '140')
        self.b150 = make_branch('فرع 150', '150')
        self.cat = make_item('cat', 'CAT')
        self.bru = make_item('bru', 'BRU')
        self.user = make_user('np_u', role='pharmacist', branch=self.b150)[1]

    def _draft(self, src, dest, item, qty, status='draft'):
        tr = TransferRequest.objects.create(
            requesting_branch=dest, supplying_branch=src, created_by=self.user, status=status)
        TransferRequestItem.objects.create(request=tr, item=item, quantity=Decimal(qty))
        return tr

    def test_open_to_branch_counts_proposed_isr(self):
        _push('100', '140', ['CAT'])
        self.assertEqual(np_.open_to_branch('140', ['CAT', 'BRU']), {'CAT'})

    def test_open_to_branch_ignores_cancelled_and_old_pushed(self):
        _push('100', '140', ['CAT'], status='cancelled')
        _push('100', '140', ['CAT'], status='pushed', pushed_at=timezone.now() - timedelta(days=30))
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_to_branch_counts_fresh_pushed(self):
        _push('100', '140', ['CAT'], status='pushed', pushed_at=timezone.now())
        with mock.patch('apps.purchasing.in_transit.max_age_days', return_value=14):
            self.assertEqual(np_.open_to_branch('140', ['CAT']), {'CAT'})

    def test_open_to_branch_counts_draft_transfer(self):
        tr = self._draft(self.b150, self.b140, self.cat, 2)
        self.assertEqual(np_.open_to_branch('140', ['CAT']), {'CAT'})
        tr.status = 'sent_to_erp'
        tr.save()
        self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_to_branch_is_per_item(self):
        self._draft(self.b150, self.b140, self.bru, 2)
        self.assertEqual(np_.open_to_branch('140', ['CAT']), set())

    def test_open_outgoing_counts_drafts_and_returns(self):
        self._draft(self.b150, self.b140, self.cat, 4)
        _push('150', '100', ['CAT'], kind='branch_to_hq', qty=3)
        self.assertEqual(np_.open_outgoing('150', ['CAT']), {'CAT': 7.0})

    def test_open_outgoing_ignores_sent_to_erp(self):
        self._draft(self.b150, self.b140, self.cat, 4, status='sent_to_erp')
        self.assertEqual(np_.open_outgoing('150', ['CAT']), {})

    def test_planner_label(self):
        from apps.purchasing.isr_guards import PLANNER_AR
        self.assertEqual(PLANNER_AR['needy'], 'احتياج الشبكة')

    def test_query_count_is_flat(self):
        """Same query count for 2 codes and 40 (EngineConfig lookup inside max_age_days adds a few fixed ones)."""
        def n(fn, codes):
            with CaptureQueriesContext(connection) as q:
                fn(codes)
            return len(q)
        few, many = ['CAT', 'BRU'], [f'C{i}' for i in range(40)]
        def to(c):
            return np_.open_to_branch('140', c)

        def out(c):
            return np_.open_outgoing('150', c)

        np_.open_to_branch('140', few)                       # warm the EngineConfig row/cache
        self.assertEqual(n(to, few), n(to, many))
        self.assertEqual(n(out, few), n(out, many))
        self.assertLessEqual(n(out, many), 3)

    def test_source_kind_choice(self):
        self.assertEqual(dict(TransferRequest.SOURCE_KIND_CHOICES).get('isr_plan'), 'خطة الشبكة')

"""Branch transfer S1 — the prepare payload and the route table (list budgets): the same queries with 2 or
27 lines, and with 3 or 8 live branches / saved routes. Live SOFTECH stock is patched out (no connection)."""
import datetime
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.batches.models import StockExpiryBalance
from apps.purchasing.models import EngineConfig
from apps.tests.factories import make_branch, make_item, make_user
from apps.transfers.models import TransferLot, TransferRequest, TransferRequestItem, TransferRoute

from .budget import assert_budget

LIVE = 'apps.purchasing.isr_fulfillment._live_stock'


class TransferPrepareBudget(TestCase):
    def setUp(self):
        self.n = 0
        EngineConfig.objects.get_or_create(pk=1)   # the first call would seed this singleton (3 one-off queries)
        self.b150 = make_branch('فرع 150', '150')
        self.b170 = make_branch('فرع 170', '170')
        _, self.me, self.client_ = make_user('perf_tr_sup', role='supervisor', branch=self.b150)
        self.tr = TransferRequest.objects.create(requesting_branch=self.b150, supplying_branch=self.b170,
                                                 created_by=self.me, status='draft')
        self._lines(2)

    def _lines(self, n=25):
        for _ in range(n):
            self.n += 1
            code = f'PF{self.n:03d}'
            item = make_item(f'صنف {self.n}', code)
            StockExpiryBalance.objects.create(branch_code='170', store_code='170', item_code=code, batch_no='B1',
                                              expiry_date=datetime.date(2027, 1, 31), qty=Decimal('50'),
                                              store_role='live')
            line = TransferRequestItem.objects.create(request=self.tr, item=item, quantity=Decimal('3'))
            if self.n % 2:   # half the lines carry saved lots, half fall back to the nearest-expiry suggestion
                TransferLot.objects.create(line=line, expiry=datetime.date(2027, 1, 31), storecode='170',
                                           qty=Decimal('3'))

    def _live(self, *a, **kw):
        codes = [f'PF{i:03d}' for i in range(1, self.n + 1)]
        return ({'170': {c: 50.0 for c in codes}}, [], {})

    def test_prepare(self):
        with mock.patch(LIVE, side_effect=self._live):
            assert_budget(self, 'transfers/{id}/prepare', self.client_, f'/api/transfers/{self.tr.id}/prepare/',
                          grow=self._lines, min_rows=25, rows_of=lambda r: len(r.data['lines']))


class TransferRoutesBudget(TestCase):
    def setUp(self):
        self.n = 0
        self.branches = [make_branch(f'فرع {c}', c) for c in ('150', '170', '140')]
        _, _, self.client_ = make_user('perf_rt_ph', role='pharmacist', branch=self.branches[0])
        self._routes(1)

    def _routes(self, n=5):
        # grows the live branches (n new branches -> pair matrix 3x3 -> 8x8) and the saved routes
        for _ in range(n):
            self.n += 1
            self.branches.append(make_branch(f'فرع X{self.n}', f'9{self.n:02d}'))
        for a in self.branches[:3]:
            for b in self.branches[3:]:
                TransferRoute.objects.update_or_create(from_branch=a, to_branch=b,
                                                       defaults={'mode': TransferRoute.MODE_DIRECT})

    def test_routes(self):
        assert_budget(self, 'transfers/routes', self.client_, '/api/transfers/routes/',
                      grow=lambda: self._routes(4), min_rows=40, rows_of=lambda r: len(r.data['pairs']))


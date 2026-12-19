"""
Query budgets for the lists that now honour `?page_size=` up to 500 (list-cap fix, task 1). Each is called
at page_size=500 with few and then many rows: the query count must not grow with the rows (a per-row query
is ten times dearer at 500 rows) and must fit its ceiling in apps/tests/perf/budgets.py.
"""
from django.test import TestCase
from django.utils import timezone

from apps.audit.models import AbuseFlag, AuditLog
from apps.branches.models import Branch
from apps.followups.models import FollowUpTask
from apps.purchasing.models import DemandCalculationRun, TransferRecommendation, TransferRecommendationRun
from apps.transfers.models import TransferRequest, TransferRequestItem
from apps.transits.models import InTransitTransfer

from ..factories import make_admin, make_branch, make_branch2, make_item, make_user
from .budget import assert_budget

BIG = {'page_size': 500}


def _count(resp):
    return len(resp.data['results'])


class ListCapBudgets(TestCase):
    def setUp(self):
        self.n = 0
        self.a, self.b = make_branch(), make_branch2()
        _, self.admin, self.client_ = make_admin('perf_cap_admin')

    def _next(self):
        self.n += 1
        return self.n

    def _transfers(self, n=25):
        for _ in range(n):
            i = self._next()
            tr = TransferRequest.objects.create(requesting_branch=self.a, supplying_branch=self.b,
                                                created_by=self.admin, reviewed_by=self.admin, status='draft')
            for k in range(2):   # lines + lots + messages are prefetched for the detail only
                TransferRequestItem.objects.create(request=tr, item=make_item(f'صنف {i}-{k}', f'T{i:03d}{k}'),
                                                   quantity=1)

    def test_transfers(self):
        self._transfers(2)
        assert_budget(self, 'transfers', self.client_, '/api/transfers/', grow=self._transfers, min_rows=25,
                      rows_of=_count, data=BIG)

    def _transits(self, n=25):
        for _ in range(n):
            InTransitTransfer.objects.create(erp_doc_number=str(7000 + self._next()), erp_supplying_branch_code='130',
                                             erp_receiving_branch_code='100', issue_date=timezone.localdate(),
                                             supplying_branch=self.a, receiving_branch=self.b,
                                             transit_status='in_transit', items_snapshot=[])

    def test_transits(self):
        self._transits(2)
        assert_budget(self, 'transits', self.client_, '/api/transits/', grow=self._transits, min_rows=25,
                      rows_of=_count, data=BIG)

    def _audit_logs(self, n=25):
        for _ in range(n):
            AuditLog.objects.create(action='user_login', user=self.admin, user_name='probe',
                                    model_name='PageSizeProbe', object_id=str(self._next()))

    def test_audit_logs(self):
        self._audit_logs(2)
        assert_budget(self, 'audit/logs', self.client_, '/api/audit/logs/', grow=self._audit_logs, min_rows=25,
                      rows_of=_count, data={**BIG, 'model_name': 'PageSizeProbe'})

    def _flags(self, n=25):
        for _ in range(n):
            AbuseFlag.objects.create(staff=self.admin, flag_type='frequent_edits', description=f'probe {self._next()}')

    def test_abuse_flags(self):
        self._flags(2)
        assert_budget(self, 'audit/flags', self.client_, '/api/audit/flags/', grow=self._flags, min_rows=25,
                      rows_of=_count, data=BIG)

    def _followups(self, n=25):
        item = make_item()
        for _ in range(n):
            FollowUpTask.objects.create(item=item, branch=self.a, task_type='refill', status='pending',
                                        due_date=timezone.localdate(), assigned_to=self.admin)

    def test_followups(self):
        self._followups(2)
        assert_budget(self, 'followups/tasks', self.client_, '/api/followups/tasks/', grow=self._followups,
                      min_rows=25, rows_of=_count, data=BIG)


class TransferRecsCapBudget(TestCase):
    def setUp(self):
        self.n = 0
        run = DemandCalculationRun.objects.create(status='success')
        self.rec_run = TransferRecommendationRun.objects.create(demand_run=run, status='success')
        self.b1 = Branch.objects.create(softech_branch_id='101', name='B1', name_ar='ب', is_active=True)
        self.b2 = Branch.objects.create(softech_branch_id='102', name='B2', name_ar='ج', is_active=True)
        _, _, self.client_ = make_user('perf_cap_buyer', role='purchasing', branch=self.b1, access_all=True)

    def _recs(self, n=25):
        for _ in range(n):
            self.n += 1
            # every other row is decided: the undo deadline reads the prefetched transfer_requests, not a query
            decided = {'status': 'approved', 'reviewed_at': timezone.now()} if self.n % 2 else {}
            TransferRecommendation.objects.create(run=self.rec_run, item=make_item(f'دواء {self.n}', f'R{self.n:05d}'),
                                                  from_branch=self.b1, to_branch=self.b2, quantity=1, **decided)

    def test_transfer_recs(self):
        self._recs(2)
        assert_budget(self, 'purchasing/transfer-recs', self.client_, '/api/purchasing/transfer-recs/',
                      grow=self._recs, min_rows=25, rows_of=_count, data=BIG)

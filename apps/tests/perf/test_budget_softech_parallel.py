"""/api/softech-parallel/gates/ and /parity-cases/ (list budget): the same queries with a few rows or many."""
from django.test import TestCase
from django.utils import timezone

from apps.branches.models import Branch
from apps.softech_parallel.models import ParityCase, WriterBranchGate
from config.writers import WRITER_FLAGS

from ..factories import make_admin
from .budget import assert_budget


class SoftechParallelBudget(TestCase):
    def setUp(self):
        self.n = 0
        _, self.admin, self.client_ = make_admin('perf_sp_admin')
        self.flags = list(WRITER_FLAGS)

    def _branches(self, n=12):
        for _ in range(n):
            self.n += 1
            Branch.objects.create(softech_branch_id=f'P{self.n}', name=f'ف{self.n}', name_ar=f'ف{self.n}',
                                  is_active=True)

    def _gates(self, n=12):
        # more live branches (synthetic rows) and real gate rows with a changed_by, both
        self._branches(n)
        for b in Branch.objects.filter(softech_branch_id__startswith='P'):
            WriterBranchGate.objects.get_or_create(flag=self.flags[0], branch=b,
                                                   defaults={'changed_by': self.admin})

    def _cases(self, n=12):
        self._branches(1)
        b = Branch.objects.filter(softech_branch_id__startswith='P').last()
        for _ in range(n):
            self.n += 1
            ParityCase.objects.create(workflow='purchase', flag=self.flags[0], branch=b, stamp=f's{self.n}',
                                      status='different', last_checked_at=timezone.now(),
                                      differences=[{'table': 't', 'kind': 'value', 'column': 'c'}])

    def test_gates_list_budget(self):
        self._gates(2)
        assert_budget(self, 'softech_parallel_gates', self.client_, '/api/softech-parallel/gates/',
                      grow=self._gates, min_rows=100, rows_of=lambda r: len(r.data['results']))

    def test_parity_list_budget(self):
        self._cases(2)
        assert_budget(self, 'softech_parallel_parity', self.client_, '/api/softech-parallel/parity-cases/',
                      grow=self._cases, min_rows=12, rows_of=lambda r: len(r.data['results']))

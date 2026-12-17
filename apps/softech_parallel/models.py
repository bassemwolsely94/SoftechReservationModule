from django.db import models


class WriterBranchGate(models.Model):
    """Per-branch switch under a global writer flag (config/writers.py). Closed by default."""
    flag = models.CharField(max_length=64)
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT,
                               related_name='writer_gates')
    is_on = models.BooleanField(default=False)
    signed_off_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey('users.StaffProfile', null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name='+')
    reason = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['flag', 'branch'],
                                               name='uniq_writer_gate_flag_branch')]

    def __str__(self):
        return f'{self.flag} @ {self.branch_id}: {"on" if self.is_on else "off"}'


class ParityCase(models.Model):
    """One checked document of a parallel-operation workflow: did our write match what SOFTECH
    itself would have written? Unique per (workflow, branch, stamp)."""
    STATUS = [('ok', 'ok'), ('different', 'different'), ('unchecked', 'unchecked')]
    workflow = models.CharField(max_length=64)
    flag = models.CharField(max_length=64)
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT,
                               related_name='parity_cases')
    doc_key = models.JSONField(default=dict)
    stamp = models.CharField(max_length=128)
    status = models.CharField(max_length=12, choices=STATUS, default='unchecked')
    differences = models.JSONField(default=list, blank=True)
    # Outcome of the latest check. `status` is sticky: once 'different' it stays so (and keeps its
    # differences) until an admin acts; last_result shows what the most recent read said.
    last_result = models.CharField(max_length=12, choices=STATUS, blank=True, default='', db_default='')
    checks = models.PositiveIntegerField(default=0)
    first_checked_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['workflow', 'branch', 'stamp'],
                                               name='uniq_parity_workflow_branch_stamp')]

    def __str__(self):
        return f'{self.workflow} @ {self.branch_id} {self.stamp}: {self.status}'

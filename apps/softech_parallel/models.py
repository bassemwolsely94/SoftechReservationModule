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

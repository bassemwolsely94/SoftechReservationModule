"""Owner Business Intelligence (apps/bi).

Company-level by design: nothing here is branch-scoped (finance ruling R7 / security decision B-1) —
the module is for the owners and their accountant, behind two locks (role + named grant), see access.py.
"""
from django.db import models


class BiAccess(models.Model):
    """A NAMED staff member allowed into owner BI (the second lock, on top of RBAC module `bi`).
    Grants/revokes are kept (revoked_at) and written to AuditLog. Mirrors PicAnalyticsAccess."""
    staff = models.ForeignKey('users.StaffProfile', on_delete=models.CASCADE, related_name='bi_grants')
    note = models.CharField(max_length=255, blank=True)
    granted_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, related_name='+')
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_by = models.ForeignKey('users.StaffProfile', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-granted_at']
        constraints = [models.UniqueConstraint(fields=['staff'], condition=models.Q(revoked_at__isnull=True),
                                               name='uniq_active_bi_access')]
        verbose_name = 'صلاحية ذكاء الأعمال'
        verbose_name_plural = 'صلاحيات ذكاء الأعمال'

    def __str__(self):
        return f'{self.staff_id} {"revoked" if self.revoked_at else "active"}'

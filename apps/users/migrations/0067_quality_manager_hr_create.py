"""Quality manager may file their own HR requests (leave, permits): grant hr:create.

Owner decision 2026-12-14 (UAT open item): every other staff role already holds hr:create.
This is the owner's explicit grant, so the one row is set to allowed (created if missing) — but only
where the hr module is already seeded, by the same rule as module_access.seeded_modules(): a row of
a role outside RBAC_ENFORCED_ROLES (the accountant's rows from 0051/0053 do not count). On a database
where hr is not seeded (a fresh or test database) one lone quality_manager row would make hr count as
seeded and drop every other role's hr create to the empty matrix; there seed_permissions adds the
full set later. Reverse turns it back off. Mirrors seed_permissions.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    RMA = apps.get_model('users', 'RoleModuleAccess')
    from core.middleware.module_access import enforced_roles
    if not RMA.objects.filter(module='hr').exclude(role__in=enforced_roles()).exists():
        return
    RMA.objects.update_or_create(role='quality_manager', module='hr', action='create',
                                 defaults={'is_allowed': True})


def backwards(apps, schema_editor):
    RMA = apps.get_model('users', 'RoleModuleAccess')
    RMA.objects.filter(role='quality_manager', module='hr', action='create').update(is_allowed=False)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0066_bi_module'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]

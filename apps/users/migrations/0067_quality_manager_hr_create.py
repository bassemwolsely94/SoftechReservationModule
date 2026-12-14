"""Quality manager may file their own HR requests (leave, permits): grant hr:create.

Owner decision 2026-12-14 (UAT open item): every other staff role already holds hr:create.
This is the owner's explicit grant, so the one row is set to allowed (created if missing).
Reverse turns it back off. Mirrors seed_permissions.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    RMA = apps.get_model('users', 'RoleModuleAccess')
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

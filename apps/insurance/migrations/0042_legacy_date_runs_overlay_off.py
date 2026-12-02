"""Legacy SoftechDateEditRun rows keep our documents unchanged on deploy (controller ruling,
Task 10 review): 0038 defaulted overlay_active=True on every existing date run, and the overlay
now reads applied OR SOFTECH-reverted runs.  Only date edits applied after this migration get
the overlay.  Touches date runs only."""
from django.db import migrations
from django.db.models import F


def legacy_overlay_off(apps, schema_editor):
    Run = apps.get_model('insurance', 'SoftechDateEditRun')
    Run.objects.filter(reverted_at__isnull=False).update(overlay_active=False,
                                                         overlay_reverted_at=F('reverted_at'))
    Run.objects.filter(reverted_at__isnull=True).update(overlay_active=False)


class Migration(migrations.Migration):
    dependencies = [('insurance', '0041_line_edit_revert_actors')]
    operations = [migrations.RunPython(legacy_overlay_off, migrations.RunPython.noop)]

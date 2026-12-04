"""Rulings R4b + finding 2 (Task 4 review): operating_expenses is a real GL expense line, not a total;
add the GL `unclassified` line («حسابات بدون بند», debit positive = reduces profit) between
financing_expenses (order 110) and income_tax (order 120)."""
from django.db import migrations


def forward(apps, schema_editor):
    BiLine = apps.get_model('bi', 'BiLine')
    BiLine.objects.filter(code='operating_expenses').update(is_total=False)
    BiLine.objects.update_or_create(code='unclassified', defaults=dict(
        kind='is', label_ar='حسابات بدون بند', label_en='Unclassified accounts', order=115,
        is_total=False, bs_side=''))


def backward(apps, schema_editor):
    BiLine = apps.get_model('bi', 'BiLine')
    BiLine.objects.filter(code='unclassified').delete()
    BiLine.objects.filter(code='operating_expenses').update(is_total=True)


class Migration(migrations.Migration):
    dependencies = [('bi', '0004_reference_plan')]
    operations = [migrations.RunPython(forward, backward)]

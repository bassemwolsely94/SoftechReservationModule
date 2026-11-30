"""manage.py bi_rebuild [--from YYYY-MM --to YYYY-MM] [--by <username>]

Rebuild owner-BI monthly actuals (ActualMonth) from the back-filled SOFTECH snapshots / closed GL
months plus allocated top-ups. Derives branch history first. Without a range: every month that has
a source. Writes BI rows only (nothing to SOFTECH or the ledger); one AuditLog row per run."""
from django.core.management.base import BaseCommand, CommandError

from apps.bi import actuals
from apps.users.models import StaffProfile


def _ym(value: str) -> tuple[int, int]:
    try:
        y, m = value.split('-')
        y, m = int(y), int(m)
    except (ValueError, TypeError, AttributeError):
        raise CommandError(f'expected YYYY-MM, got "{value}"')
    if not 1 <= m <= 12:
        raise CommandError(f'expected YYYY-MM, got "{value}"')
    return y, m


class Command(BaseCommand):
    help = 'Rebuild owner BI monthly actuals (SOFTECH / GL + top-ups)'

    def add_arguments(self, parser):
        parser.add_argument('--from', dest='start', help='first month, YYYY-MM')
        parser.add_argument('--to', dest='end', help='last month, YYYY-MM')
        parser.add_argument('--by', help='username running it (audited; default: system)')

    def handle(self, *args, **o):
        by = None
        if o['by']:
            by = (StaffProfile.objects.filter(user__username=o['by'], is_active=True)
                  .select_related('user').first())
            if by is None:
                raise CommandError(f'--by: no active staff profile for username "{o["by"]}"')
        if bool(o['start']) != bool(o['end']):
            raise CommandError('give both --from and --to, or neither')
        if o['start']:
            start, end = _ym(o['start']), _ym(o['end'])
            if start > end:
                raise CommandError('--from is after --to')
            months = actuals.month_range(start, end)
        else:
            months = actuals.months_with_source()
        result = actuals.rebuild(months, by=by)
        c = result['counts']
        self.stdout.write(f'{result["from"]}..{result["to"]}: {len(result["months"])} months, '
                          f'softech={c["softech"]} gl={c["gl"]} topup={c["topup"]}, '
                          f'history changed={result["history_changed"]}')
        if result['failed']:
            for label, err in result['failed'].items():
                self.stderr.write(f'{label}: {err}')
            raise CommandError(f'{len(result["failed"])} month(s) failed')

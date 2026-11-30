"""manage.py bi_import_workbook <path> --by <username>

Import the owner's workbook (sheet «نبيل»): official yearly/H1 income-statement figures and the
reference plan. Reads cached values only; audited; unknown row labels are reported, not guessed."""
from django.core.management.base import BaseCommand, CommandError

from apps.bi import official
from apps.users.models import StaffProfile


class Command(BaseCommand):
    help = 'Import the owner workbook (sheet «نبيل») into official figures + the reference plan'

    def add_arguments(self, parser):
        parser.add_argument('path')
        parser.add_argument('--by', required=True, help='username of the person importing (audited)')

    def handle(self, *args, **o):
        by = StaffProfile.objects.filter(user__username=o['by'], is_active=True).select_related('user').first()
        if by is None:
            raise CommandError(f'--by: no active staff profile for username "{o["by"]}"')
        res = official.import_workbook(o['path'], by=by)
        for e in res['errors']:
            self.stderr.write(f'error row {e["row"]} col {e["col"]}: {e["message"]}')
        for u in res['unknown_labels']:
            self.stdout.write(f'unknown label row {u["row"]}: {u["label"]}')
        if res['errors']:
            raise CommandError('nothing saved')
        self.stdout.write(f'saved {res["saved"]} figures; plan years {res["plan_years"]}')

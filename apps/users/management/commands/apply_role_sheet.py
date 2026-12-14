"""Apply the owner's real-roles sheet (UAT D4, owner 2026-12-14).

    manage.py apply_role_sheet private/real-roles-2026-12-14.xlsx              # preview only
    manage.py apply_role_sheet <sheet> --apply --by <admin username>          # write

The sheet is the one exported for the owner: column A = staff profile id, B = username, J = «NEW ROLE».
A blank J, or J equal to the current role, changes nothing. A row whose username no longer matches its
id, or whose role is not a known role, stops the whole run before any write. Every change is one
UserActivityLog «role_changed» row (who / when / before / after, note = the sheet name), all in one
transaction. The sheet holds staff names: it lives in the git-ignored private/ folder, never in git.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.users.models import StaffProfile, UserActivityLog
from apps.users.roles import ROLE_CHOICES

COL_ID, COL_USERNAME, COL_NEW_ROLE = 0, 1, 9


def read_changes(path):
    """[(profile, old_role, new_role)] from the sheet; raises CommandError on any bad row."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:                                   # read-only workbooks hold the file open until closed
        rows = list(wb.worksheets[0].iter_rows(min_row=2, values_only=True))
    finally:
        wb.close()
    roles = {k for k, _ in ROLE_CHOICES}
    changes, problems = [], []
    for n, row in enumerate(rows, start=2):
        if not row or row[COL_ID] in (None, ''):
            continue
        new = str(row[COL_NEW_ROLE] or '').strip()
        if not new:
            continue
        if new not in roles:
            problems.append(f'row {n}: unknown role "{new}"')
            continue
        profile = StaffProfile.objects.select_related('user').filter(pk=row[COL_ID]).first()
        if not profile or profile.user.username != str(row[COL_USERNAME] or ''):
            problems.append(f'row {n}: id {row[COL_ID]} does not match its username')
            continue
        if profile.role != new:
            changes.append((profile, profile.role, new))
    if problems:
        raise CommandError('Nothing written:\n' + '\n'.join(problems))
    return changes


class Command(BaseCommand):
    help = "Apply the owner's real-roles sheet (preview unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument('sheet')
        parser.add_argument('--apply', action='store_true', help='write the changes (default: preview)')
        parser.add_argument('--by', default='', help='username of the admin applying it (needed with --apply)')

    def handle(self, *args, sheet, apply, by, **opts):
        path = Path(sheet)
        if not path.is_file():
            raise CommandError(f'No sheet at {sheet}')
        actor = None
        if apply:
            actor = StaffProfile.objects.filter(user__username=by, role='admin', is_active=True).first()
            if not actor:
                raise CommandError('--apply needs --by <an active admin username>')
        changes = read_changes(path)
        for profile, old, new in changes:
            self.stdout.write(f'{profile.pk:>6}  {profile.user.username:<20} {old} -> {new}')
        if not apply:
            self.stdout.write(self.style.WARNING(f'Preview: {len(changes)} change(s). Add --apply --by <admin> to write.'))
            return
        with transaction.atomic():
            for profile, old, new in changes:
                profile.role = new
                profile.save(update_fields=['role'])
                UserActivityLog.objects.create(
                    target_user=profile, changed_by=actor, action='role_changed',
                    old_value={'role': old}, new_value={'role': new},
                    note=f'owner role sheet {path.name} (UAT D4)')
        self.stdout.write(self.style.SUCCESS(f'Applied {len(changes)} role change(s).'))

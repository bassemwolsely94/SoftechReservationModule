"""manage.py bi_grant --username <u> [--revoke] --by <u>

Grant (or revoke) the named owner-BI access. The bootstrap path: the first grant holder
cannot be created through the API, which itself needs a grant. Audited like the API."""
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from apps.bi import access
from apps.users.models import StaffProfile


def _staff(username, label):
    p = StaffProfile.objects.filter(user__username=username, is_active=True).select_related('user').first()
    if p is None:
        raise CommandError(f'{label}: no active staff profile for username "{username}"')
    return p


class Command(BaseCommand):
    help = 'Grant or revoke named owner Business Intelligence access'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True, help='staff member to grant / revoke')
        parser.add_argument('--by', required=True, help='username of the admin doing it (audited)')
        parser.add_argument('--revoke', action='store_true')
        parser.add_argument('--note', default='')

    def handle(self, *args, **o):
        by = _staff(o['by'], '--by')
        if by.role != access.MANAGER_ROLE:
            raise CommandError('--by must be an admin')
        staff = _staff(o['username'], '--username')
        if o['revoke']:
            access.revoke(staff, by)
            self.stdout.write(self.style.SUCCESS(f'revoked: {o["username"]}'))
            return
        try:
            access.grant(staff, by, o['note'])
        except IntegrityError:
            raise CommandError(f'{o["username"]} already holds an active grant')
        self.stdout.write(self.style.SUCCESS(f'granted: {o["username"]}'))

"""
python manage.py softech_spids            # HQ
python manage.py softech_spids --all      # HQ + every operational branch server
python manage.py softech_spids --host 192.168.1.5 --port 5000

Read-only: lists our SOFTECH login's sessions (and anything currently blocked) from
master..sysprocesses, flagging blocked / long-running ones — so a hung, locking session
is visible at a glance. Never kills anything (KILL is a write, blocked by the gate).
Owner/DBA diagnostic; not scheduled.
"""
from django.core.management.base import BaseCommand

from apps.sync.spid_diag import collect_spids, classify, our_login


_FLAG_ORDER = {'blocked': 0, 'long-run': 1, 'active': 2, 'idle': 3}


class Command(BaseCommand):
    help = 'Read-only list of our SOFTECH sessions (master..sysprocesses) to spot hung/locking ones.'

    def add_arguments(self, parser):
        parser.add_argument('--host', default=None, help='branch db_host to inspect (default: HQ)')
        parser.add_argument('--port', type=int, default=5000)
        parser.add_argument('--all', action='store_true',
                            help='sweep HQ + all operational branch servers')
        parser.add_argument('--long-seconds', type=int, default=120,
                            help='flag a running session older than this as long-run (default 120)')

    def handle(self, *args, **opts):
        from config.sybase import get_sybase_connection, get_branch_connection

        targets = [('HQ', None, None)]
        if opts['all']:
            from apps.branches.models import Branch
            # Branch.kind is the only liveness authority; retail() = the operational
            # branch servers (HQ is already targets[0], via the default connection).
            branches = (Branch.objects.retail()
                        .exclude(db_host='').exclude(db_host__isnull=True)
                        .order_by('softech_branch_id'))
            targets += [(f'branch {b.softech_branch_id}', b.db_host, b.db_port or 5000)
                        for b in branches]
        elif opts['host']:
            targets = [(f'host {opts["host"]}', opts['host'], opts['port'])]

        login = our_login()
        for label, host, port in targets:
            try:
                conn = (get_branch_connection(host, port, interactive=True) if host
                        else get_sybase_connection(interactive=True))
            except Exception as exc:
                self.stdout.write(self.style.WARNING(f'{label}: connect failed — {str(exc)[:160]}'))
                continue
            try:
                sessions = collect_spids(conn, login)
            except Exception as exc:
                self.stdout.write(self.style.ERROR(f'{label}: query failed — {str(exc)[:160]}'))
                continue
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
            self._print(label, sessions, login, opts['long_seconds'])

    def _print(self, label, sessions, login, long_seconds):
        for s in sessions:
            s['flag'] = classify(s, long_seconds)
        sessions.sort(key=lambda s: (_FLAG_ORDER.get(s['flag'], 9), -s['cpu']))

        ours = [s for s in sessions if s['login'] == login]
        blocked = [s for s in sessions if s['flag'] == 'blocked']
        longrun = [s for s in sessions if s['flag'] == 'long-run']
        head = (f'\n=== {label} — login "{login}": {len(ours)} session(s) · '
                f'{len(blocked)} blocked · {len(longrun)} long-running ===')
        self.stdout.write(self.style.MIGRATE_HEADING(head))
        if not sessions:
            self.stdout.write('  (none)')
            return
        self.stdout.write('  %-6s %-9s %-13s %-14s %-9s %8s %8s  %-16s %s' % (
            'spid', 'flag', 'status', 'cmd', 'blockedBy', 'cpu', 'io', 'login_time', 'host/prog'))
        for s in sessions:
            lb = s['login_time'].strftime('%m-%d %H:%M:%S') if s['login_time'] else '—'
            blk = f"{s['blocked_by']}({s['time_blocked']}s)" if s['blocked_by'] else '—'
            style = (self.style.ERROR if s['flag'] == 'blocked'
                     else self.style.WARNING if s['flag'] == 'long-run'
                     else lambda x: x)
            self.stdout.write(style('  %-6s %-9s %-13s %-14s %-9s %8s %8s  %-16s %s/%s' % (
                s['spid'], s['flag'], s['status'][:13], s['cmd'][:14], blk,
                s['cpu'], s['io'], lb, s['host'][:12], s['program'][:18])))

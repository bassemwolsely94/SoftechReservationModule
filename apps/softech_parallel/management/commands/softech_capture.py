"""softech_capture begin|end — record every row SOFTECH changes while a sample document is keyed,
on the named TEST server only. Files go to settings.SOFTECH_CAPTURE_DIR, never inside the repo."""
import json
import os
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.softech_parallel.capture import DuplicateKeyError, diff_snapshots, snapshot


def _open(branch):
    from config import sybase
    if branch:
        from apps.branches.models import Branch
        b = Branch.objects.filter(softech_branch_id=str(branch)).first()
        if b is None or not (b.db_host or '').strip():
            raise CommandError(f'branch {branch} has no server address')
        return sybase.get_branch_connection(b.db_host, b.db_port or 5000)
    return sybase.get_sybase_connection()


class Command(BaseCommand):
    help = 'Native capture (snapshot + diff) against the SOFTECH test server.'

    def add_arguments(self, p):
        p.add_argument('action', choices=['begin', 'end'])
        p.add_argument('name')
        p.add_argument('--spec')
        p.add_argument('--branch')
        p.add_argument('--param', action='append', default=[])

    def handle(self, *a, action, name, spec=None, branch=None, param=(), **kw):
        d = (getattr(settings, 'SOFTECH_CAPTURE_DIR', '') or '').strip()
        if not d:
            raise CommandError('SOFTECH_CAPTURE_DIR is not set')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or name.startswith('.'):
            raise CommandError('invalid capture name')
        os.makedirs(d, exist_ok=True)
        before_path = os.path.join(d, f'{name}.before.json')
        params = {}
        for kv in param:
            k, sep, v = kv.partition('=')
            if not sep:
                raise CommandError('--param must be k=v')
            if k in params:              # --param item=1 --param item=2 → a list, for `in (:item)`
                old = params[k]
                v = (old if isinstance(old, list) else [old]) + [v]
            params[k] = v
        if action == 'begin':
            spec = spec or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))), 'capture_specs', 'generic.json')
            with open(spec, encoding='utf-8') as f:
                spec_d = json.load(f)
            payload_extra = {'spec': spec_d, 'params': params, 'branch': branch}
        else:
            with open(before_path, encoding='utf-8') as f:
                saved = json.load(f)
            spec_d, params, branch = saved['spec'], saved.get('params', {}), saved.get('branch')
        from config import sybase
        conn = _open(branch)
        try:
            err = sybase.test_server_error(conn)
            if err:
                raise CommandError(err)
            snap = snapshot(conn, spec_d, params)
        finally:
            try:
                conn.close()
            except Exception:
                pass
        if action == 'begin':
            self._dump(before_path, dict(payload_extra, snapshot=snap))
            self.stdout.write(f'before snapshot saved: {before_path}')
        else:
            try:
                diff = diff_snapshots(saved['snapshot'], snap, spec_d)
            except DuplicateKeyError as e:
                raise CommandError(str(e))
            out = os.path.join(d, f'{name}.json')
            self._dump(out, {'spec': spec_d, 'before': saved['snapshot'], 'after': snap, 'diff': diff})
            self.stdout.write(f'capture written: {out}')

    @staticmethod
    def _dump(path, obj):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

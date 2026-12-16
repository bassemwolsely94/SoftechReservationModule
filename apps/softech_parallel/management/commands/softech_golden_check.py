"""softech_golden_check <native_capture> <our_capture> — compare two capture files' diffs.
Output goes to the operator console only (rows are test-copy data; never log them)."""
import json

from django.core.management.base import BaseCommand, CommandError

from apps.softech_parallel.golden import compare

DEFAULT_ALLOWED = {('*', 'trans_time'), ('*', 'table_dumped')}


def _pair(s):
    t, sep, c = s.partition('.')
    if not sep or not t or not c:
        raise CommandError(f'expected table.column, got {s!r}')
    return t.lower(), c.lower()


class Command(BaseCommand):
    help = 'Compare our capture against the native capture; exit 1 on any mismatch.'

    def add_arguments(self, p):
        p.add_argument('native')
        p.add_argument('ours')
        p.add_argument('--allowed', action='append', default=[])
        p.add_argument('--renumber', action='append', default=[])

    def handle(self, *a, native, ours, allowed=(), renumber=(), **kw):
        with open(native, encoding='utf-8') as f:
            nd = json.load(f)['diff']
        with open(ours, encoding='utf-8') as f:
            od = json.load(f)['diff']
        allow = set(DEFAULT_ALLOWED) | {_pair(s) for s in allowed}
        ren = {}
        for s in renumber:
            t, c = _pair(s)
            ren.setdefault(t, []).append(c)
        try:
            mism = compare(nd, od, allowed_columns=allow, renumber=ren)
        except ValueError as e:
            raise CommandError(str(e))
        def changed(d):
            return any(v.get('inserted') or v.get('deleted') or v.get('updated')
                       for k, v in d.items() if k != '_unlisted_count_changes') \
                or bool(d.get('_unlisted_count_changes'))
        if not changed(nd) and not changed(od):
            self.stdout.write('WARNING: both captures contain no changes (vacuous pass)')
        for m in mism:
            self.stdout.write(f"{m['table']} {m['kind']} column={m['column']} key={m['key']} "
                              f"native={m['native']} ours={m['ours']}")
        if mism:
            raise CommandError(f'{len(mism)} mismatch(es)')
        self.stdout.write('golden check passed: no mismatches')

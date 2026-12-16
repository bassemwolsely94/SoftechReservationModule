"""Native capture for SOFTECH parallel operation (Stage 0): snapshot listed tables + row counts of
every user table, then diff two snapshots. Pure functions apart from `snapshot`, which only reads
through the connection it is given. Values are bound with `?`, never formatted into SQL."""
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal

from django.core.management.base import CommandError

_PLACEHOLDER = re.compile(r':([A-Za-z_][A-Za-z0-9_]*)')
_IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def normalise_value(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        s = format(v.normalize(), 'f')
        return s if s != '-0' else '0'
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.hex()
    return str(v).rstrip()


def translate_where(where, params):
    """':name' -> '?' in order; returns (sql, [values]). Unknown names are refused."""
    args = []

    def sub(m):
        name = m.group(1)
        if name not in params:
            raise CommandError(f'where parameter :{name} was not given with --param')
        args.append(params[name])
        return '?'
    return _PLACEHOLDER.sub(sub, where), args


def _ident(name):
    if not _IDENT.match(name or ''):
        raise CommandError('invalid table name in capture spec')
    return name


def _rows(cur, sql, args=None):
    cur.execute(sql, args) if args else cur.execute(sql)
    cols = [d[0].lower() for d in cur.description]
    return [{c: normalise_value(v) for c, v in zip(cols, r)} for r in cur.fetchall()]


def snapshot(conn, spec, params):
    cur = conn.cursor()
    try:
        tables, counts = {}, {}
        for t in spec.get('tables', []):
            name = _ident(t['name'])
            sql = f'select * from {name}'
            args = []
            if t.get('where'):
                w, args = translate_where(t['where'], params or {})
                sql += f' where {w}'
            tables[name] = _rows(cur, sql, args)
        if spec.get('count_all_tables'):
            cur.execute("select name from sysobjects where type = 'U'")
            names = [str(r[0]).strip() for r in cur.fetchall()]
            for n in names:
                if not _IDENT.match(n):
                    continue
                cur.execute(f'select count(*) from {n}')
                counts[n.lower()] = int(cur.fetchone()[0])
        return {'tables': tables, 'counts': counts}
    finally:
        try:
            cur.close()
        except Exception:
            pass


def _norm_row(row):
    return {k: normalise_value(v) for k, v in row.items()}


def _fp(row):
    return tuple(sorted(row.items()))


def _diff_table(before, after, key):
    before = [_norm_row(r) for r in before]
    after = [_norm_row(r) for r in after]
    if key:
        bmap = {tuple(r.get(k) for k in key): r for r in before}
        amap = {tuple(r.get(k) for k in key): r for r in after}
        out = {'inserted': [], 'deleted': [], 'updated': []}
        for k, r in amap.items():
            if k not in bmap:
                out['inserted'].append(r)
            elif bmap[k] != r:
                out['updated'].append({'key': dict(zip(key, k)), 'before': bmap[k], 'after': r})
        out['deleted'] = [r for k, r in bmap.items() if k not in amap]
        return out
    bc, ac = Counter(_fp(r) for r in before), Counter(_fp(r) for r in after)
    by_fp = {_fp(r): r for r in before + after}
    ins, dele = [], []
    for fp, n in ac.items():
        ins += [by_fp[fp]] * max(0, n - bc.get(fp, 0))
    for fp, n in bc.items():
        dele += [by_fp[fp]] * max(0, n - ac.get(fp, 0))
    # keep first-seen order from `after` for inserted
    order = {_fp(r): i for i, r in enumerate(after)}
    ins.sort(key=lambda r: order.get(_fp(r), 0))
    return {'inserted': ins, 'deleted': dele, 'updated': []}


def diff_snapshots(before, after, spec):
    out = {}
    listed = set()
    for t in spec.get('tables', []):
        name = t['name']
        listed.add(name.lower())
        out[name] = _diff_table(before['tables'].get(name, []), after['tables'].get(name, []),
                                t.get('key'))
    bc, ac = before.get('counts', {}), after.get('counts', {})
    out['_unlisted_count_changes'] = {
        n: [bc.get(n), ac.get(n)]
        for n in sorted(set(bc) | set(ac))
        if n not in listed and bc.get(n) != ac.get(n)}
    return out

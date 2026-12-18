"""Golden comparison of our run's capture diff against the native SOFTECH capture diff.
Pure functions; no I/O. User-code columns can never be allowed (they must match exactly)."""
UNLISTED = '_unlisted_count_changes'
USER_CODE_COLUMNS = {'usercode', 'user_code', 'userid'}


def _is_int(v):
    try:
        int(str(v).strip())
        return True
    except (TypeError, ValueError):
        return False


def _rank_map(diff, renumber):
    vals = set()
    for table, cols in renumber.items():
        part = diff.get(table) or {}
        rows = list(part.get('inserted', [])) + list(part.get('deleted', []))
        for u in part.get('updated', []):
            rows += [u.get('key') or {}, u.get('before') or {}, u.get('after') or {}]
        for row in rows:
            for c in cols:
                v = row.get(c)
                if v is not None and _is_int(v):
                    vals.add(int(str(v).strip()))
    return {v: str(i + 1) for i, v in enumerate(sorted(vals))}


def _clean(row, table, allowed, cols, ranks):
    out = {}
    for c, v in (row or {}).items():
        if (table, c) in allowed or ('*', c) in allowed:
            continue
        if c in cols and v is not None and _is_int(v):
            v = ranks.get(int(str(v).strip()), v)
        out[c] = v
    return out


def _freeze(row):
    return tuple(sorted(row.items()))


def _prepare(diff, allowed, renumber):
    ranks = _rank_map(diff, renumber)
    out = {}
    for table, part in diff.items():
        if table == UNLISTED:
            continue
        cols = set(renumber.get(table, []))

        def clean(r, table=table, cols=cols):
            return _clean(r, table, allowed, cols, ranks)
        out[table] = {
            'inserted': [clean(r) for r in part.get('inserted', [])],
            'deleted': [clean(r) for r in part.get('deleted', [])],
            'updated': [{'key': clean(u.get('key')), 'after': clean(u.get('after'))}
                        for u in part.get('updated', [])],
        }
    return out


def _multiset_diff(native_rows, our_rows):
    ours = {}
    for r in our_rows:
        ours.setdefault(_freeze(r), []).append(r)
    missing = []
    for r in native_rows:
        bucket = ours.get(_freeze(r))
        if bucket:
            bucket.pop()
        else:
            missing.append(r)
    extra = [r for b in ours.values() for r in b]
    return missing, extra


def _lower_tables(diff):
    return {(t if t == UNLISTED else t.lower()): v for t, v in diff.items()}


def compare(native, ours, *, allowed_columns, renumber):
    """Compare two CaptureDiffs. Inserted/deleted rows are compared as multisets; updated rows are
    paired by key and compared on key+after only, because both runs start from the same restored
    baseline (so `before` is identical by construction)."""
    for table, col in allowed_columns:
        if col.lower() in USER_CODE_COLUMNS:
            raise ValueError(f'user code column may not be allowed to differ: {table}.{col}')
    for cols in renumber.values():
        for col in cols:
            if col.lower() in USER_CODE_COLUMNS:
                raise ValueError(f'user code column may not be renumbered: {col}')
    allowed_columns = {(t.lower(), c.lower()) for t, c in allowed_columns}
    renumber = {t.lower(): [c.lower() for c in cols] for t, cols in renumber.items()}
    native, ours = _lower_tables(native), _lower_tables(ours)
    n = _prepare(native, allowed_columns, renumber)
    o = _prepare(ours, allowed_columns, renumber)
    out = []
    empty = {'inserted': [], 'deleted': [], 'updated': []}
    for table in sorted(set(n) | set(o)):
        np_, op = n.get(table, empty), o.get(table, empty)
        for part in ('inserted', 'deleted'):
            missing, extra = _multiset_diff(np_[part], op[part])
            for r in missing:
                out.append({'table': table, 'kind': 'missing', 'key': r, 'column': None,
                            'native': None, 'ours': None})
            for r in extra:
                out.append({'table': table, 'kind': 'extra', 'key': r, 'column': None,
                            'native': None, 'ours': None})
        ours_by_key = {}
        for u in op['updated']:
            ours_by_key.setdefault(_freeze(u['key']), []).append(u)
        for u in np_['updated']:
            bucket = ours_by_key.get(_freeze(u['key']))
            if not bucket:
                out.append({'table': table, 'kind': 'missing', 'key': u['key'], 'column': None,
                            'native': None, 'ours': None})
                continue
            v = bucket.pop()
            for c in sorted(set(u['after']) | set(v['after'])):
                if u['after'].get(c) != v['after'].get(c):
                    out.append({'table': table, 'kind': 'value', 'key': u['key'], 'column': c,
                                'native': u['after'].get(c), 'ours': v['after'].get(c)})
        for bucket in ours_by_key.values():
            for v in bucket:
                out.append({'table': table, 'kind': 'extra', 'key': v['key'], 'column': None,
                            'native': None, 'ours': None})
    nu, ou = native.get(UNLISTED) or {}, ours.get(UNLISTED) or {}
    for t in sorted(set(nu) | set(ou)):
        if nu.get(t) == ou.get(t):
            continue
        kind = 'missing' if t not in ou else 'extra' if t not in nu else 'value'
        out.append({'table': t, 'kind': kind, 'key': {}, 'column': None,
                    'native': None if t not in nu else str(nu[t]),
                    'ours': None if t not in ou else str(ou[t])})
    return out

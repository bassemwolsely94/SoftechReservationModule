"""
apps/batches/stock_expiry.py

Multi-node sweep of SOFTECH `stkbalexpiry` (current on-hand per-batch expiry) into
the local `StockExpiryBalance` mirror — HQ/central + every operational branch's
own Sybase node — so the FEFO tabs show live near-expiry / expired stock chain-
wide without hitting 6 flaky nodes on every page load.

Resilient per node: an unreachable branch is skipped (its previously-synced rows
are kept) and recorded in the run detail; the others still refresh. Each node's
rows are REPLACED atomically (current-balance snapshot, not additive).
"""
import datetime as _dt
import logging
from decimal import Decimal, InvalidOperation

logger = logging.getLogger('elrezeiky.batches')

from .store_roles import CLOSED, LIVE, QUARANTINE_ROLES, ROLE_LABELS

# All on-hand expiry rows on a node (near-future AND already-expired backlog).
# RD-5: stkbalexpiry holds SIGNED rows (sp_expirytrans books an out with no matching batch as a
# NEGATIVE row) and synthetic doccode='50' placeholder rows (sp_stkbalexpiry_from_stkbal). So we read
# every non-zero row plus the store's stkbal.nowqty, and net them in `net_expiry_rows`.
_SQL = (
    "SET ROWCOUNT 0 "
    "SELECT sbe.itemcode, sbe.itemexpirydate, sbe.itemqty, sbe.storecode, "
    "       sbe.batchno, i.itemname, sbe.doccode, sb.nowqty "
    "FROM SOFTECHDB9.dbo.stkbalexpiry sbe "
    "JOIN SOFTECHDB9.dbo.items i ON i.itemcode = sbe.itemcode "
    "LEFT JOIN SOFTECHDB9.dbo.stkbal sb ON sb.storecode = sbe.storecode AND sb.itemcode = sbe.itemcode "
    "WHERE sbe.itemqty <> 0"
)

PLACEHOLDER_DOCCODE = '50'     # sp_stkbalexpiry_from_stkbal: balance with no expiry detail, dated @date


def net_expiry_rows(rows):
    """RD-5. `rows` = [(item, expiry_date, qty, store, batch, name, doccode, nowqty)] (the last two
    optional). Returns [(item, expiry_date, qty, store, batch, name, untracked)] with qty > 0:

    * doccode '50' placeholder rows are returned with untracked=True (their date is a placeholder, not a
      real expiry) and are not netted against real batches;
    * per (store, item) the real rows' negative qty (an out with no batch) is taken off the EARLIEST
      expiry first (FEFO — the batch the pharmacy would have dispensed), never leaving a negative row;
    * if the batches still total more than stkbal.nowqty, the excess is trimmed from the LATEST expiry
      (we keep the earliest-expiring units, the conservative side for an expiry alert).
    """
    groups = {}
    out = []
    for r in rows:
        item, exp, qty, store, batch, name = r[0], r[1], r[2], r[3], r[4], r[5]
        doccode = _s(r[6]) if len(r) > 6 else ''
        nowqty = r[7] if len(r) > 7 else None
        if doccode == PLACEHOLDER_DOCCODE:
            if qty > 0:
                out.append((item, exp, qty, store, batch, name, True))
            continue
        g = groups.setdefault((store, item), {'rows': [], 'now': nowqty})
        g['rows'].append([exp, qty, batch, name])
    for (store, item), g in groups.items():
        real = sorted(g['rows'], key=lambda x: x[0])
        debt = sum((-x[1] for x in real if x[1] < 0), Decimal('0'))
        pos = [[x[0], x[1], x[2], x[3]] for x in real if x[1] > 0]
        for x in pos:                                   # earliest first
            if debt <= 0:
                break
            take = min(x[1], debt)
            x[1] -= take
            debt -= take
        pos = [x for x in pos if x[1] > 0]
        if g['now'] is not None:
            cap = max(_to_dec(g['now']), Decimal('0'))
            excess = sum((x[1] for x in pos), Decimal('0')) - cap
            for x in reversed(pos):                     # latest first
                if excess <= 0:
                    break
                cut = min(x[1], excess)
                x[1] -= cut
                excess -= cut
        for x in pos:
            if x[1] > 0:
                out.append((item, x[0], x[1], store, x[2], x[3], False))
    return out


def _s(v):
    return '' if v is None else str(v).strip()


def _to_date(v):
    if v is None:
        return None
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    s = str(v)[:10]
    try:
        return _dt.datetime.strptime(s, '%Y-%m-%d').date()
    except ValueError:
        return None


def _to_dec(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0')


def _node_conn(branch):
    """Open the Sybase connection for a branch's node. Only HQ may fall back to central: any other
    branch with no address would be mirrored as a second copy of HQ's stock (test branch B01)."""
    from config.sybase import get_sybase_connection, get_branch_connection
    host = (branch.db_host or '').strip()
    if not host:
        if not branch.is_hq:
            raise ValueError(f'branch {branch.softech_branch_id} has no server address (db_host)')
        return get_sybase_connection()
    return get_branch_connection(host, branch.effective_db_port,
                                 branch.db_name or 'SOFTECHDB9')


def sync_stock_expiry_all(run=None, only_branch=None, timeout=180):
    """Sweep every operational node's stkbalexpiry into StockExpiryBalance.
    Returns a summary dict; updates `run` (StockExpirySyncRun) if given."""
    from django.db import transaction
    from apps.branches.models import Branch
    from .models import StockExpiryBalance

    from .store_roles import resolver
    role_of = resolver()

    qs = Branch.objects.live().filter(is_operational=True)   # a paused branch's server may be off
    if only_branch:
        qs = qs.filter(softech_branch_id=str(only_branch))
    branches = list(qs)

    detail, total_rows, ok, failed = {}, 0, 0, 0
    for b in branches:
        bc = b.softech_branch_id
        try:
            conn = _node_conn(b)
            try:
                cur = conn.cursor()
                cur.execute(_SQL, timeout=timeout)
                rows = cur.fetchall()
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        except Exception as e:
            failed += 1
            detail[bc] = {'ok': False, 'error': str(e)[:200]}
            logger.warning('[StockExpiry] branch %s node unreachable/failed: %s', bc, e)
            continue

        clean = []
        for r in rows:
            ic = _s(r[0])
            exp = _to_date(r[1])
            if not ic or exp is None:
                continue
            clean.append((ic, exp, _to_dec(r[2]), _s(r[3]), _s(r[4]), _s(r[5]),
                          _s(r[6]) if len(r) > 6 else '', r[7] if len(r) > 7 else None))
        objs = []
        for ic, exp, qty, store, batch, name, untracked in net_expiry_rows(clean):
            role = role_of(bc, store)
            objs.append(StockExpiryBalance(
                branch_code=bc, store_code=store[:10], item_code=ic[:6],
                item_name=name[:255], batch_no=batch[:50],
                expiry_date=exp, qty=qty, is_untracked=untracked,
                is_quarantine=role in QUARANTINE_ROLES, store_role=role,
            ))
        with transaction.atomic():
            StockExpiryBalance.all_rows.filter(branch_code=bc).delete()
            StockExpiryBalance.objects.bulk_create(objs, batch_size=1000)
        ok += 1
        total_rows += len(objs)
        detail[bc] = {'ok': True, 'rows': len(objs)}
        logger.info('[StockExpiry] branch %s synced %d rows', bc, len(objs))

    if run is not None:
        run.nodes_total = len(branches)
        run.nodes_ok = ok
        run.nodes_failed = failed
        run.rows_synced = total_rows
        run.detail = detail
        run.finish('success' if failed == 0 else ('partial' if ok else 'failed'))

    return {'nodes': len(branches), 'ok': ok, 'failed': failed,
            'rows': total_rows, 'detail': detail}


# ── Read side: report + KPI summary over the mirror ───────────────────────────

def _expiry_tier(days):
    if days is None:
        return None
    if days < 0:
        return 'expired'
    if days <= 30:
        return 'critical'
    if days <= 90:
        return 'high'
    if days <= 180:
        return 'watch'
    return 'ok'


def _roles(include_quarantine=False, roles=None):
    """The store roles a read covers. Default live; include_quarantine adds 102/103/105; an explicit
    roles list wins. Closed stores are never returned (owner, 2026-10-31)."""
    if roles:
        picked = [r for r in roles if r in ROLE_LABELS]
    else:
        picked = [LIVE] + (list(QUARANTINE_ROLES) if include_quarantine else [])
    return [r for r in picked if r != CLOSED]


def stock_expiry_report(mode='near', within_days=180, branch_codes=None,
                        store_codes=None, exp_from=None, exp_to=None,
                        include_quarantine=False, imported_only=False,
                        fridge_only=False, medicine_type=None, sort=None, limit=3000, roles=None):
    """
    Per-item near-expiry / expired report over the StockExpiryBalance mirror,
    enriched with economics + attributes (reuses the audit's item map).

    mode : 'near' (today … today+within_days) | 'expired' (< today) |
           'range' (expiry between exp_from … exp_to — the active on-hand batch
           expiry) | 'all'.
    store_codes : optional list of storecodes (HQ/branch warehouses) to include.
    roles : store roles (P-26) — default live; include_quarantine adds 102/103/105; never closed.
    Rows are the per-batch mirror rows filtered by expiry, then aggregated per item
    (so total_qty / batch_count / earliest-latest reflect only the matching batches).
    """
    import datetime as _d
    from django.db.models import Sum, Min, Max, Count
    from .models import StockExpiryBalance
    from .expiry_audit import _item_attr_map

    today = _d.date.today()
    qs = StockExpiryBalance.objects.filter(store_role__in=_roles(include_quarantine, roles))
    if branch_codes:
        qs = qs.filter(branch_code__in=list(branch_codes))
    if store_codes:
        qs = qs.filter(store_code__in=list(store_codes))
    if mode == 'expired':
        qs = qs.filter(expiry_date__lt=today)
    elif mode == 'near':
        qs = qs.filter(expiry_date__gte=today,
                       expiry_date__lte=today + _d.timedelta(days=int(within_days)))
    elif mode == 'range':
        if exp_from:
            qs = qs.filter(expiry_date__gte=exp_from)
        if exp_to:
            qs = qs.filter(expiry_date__lte=exp_to)
    # mode == 'all' → no expiry filter

    agg = (qs.values('item_code')
             .annotate(total_qty=Sum('qty'), earliest=Min('expiry_date'),
                       latest=Max('expiry_date'), batch_count=Count('id')))
    per = {r['item_code']: r for r in agg}
    if not per:
        return []

    codes = list(per.keys())
    # branches / stores per item
    br_by_item, st_by_item = {}, {}
    for ic, bc in qs.values_list('item_code', 'branch_code').order_by().distinct():
        br_by_item.setdefault(ic, set()).add(bc)
    for ic, sc in qs.values_list('item_code', 'store_code').order_by().distinct():
        if sc:
            st_by_item.setdefault(ic, set()).add(sc)
    names = dict(qs.exclude(item_name='').values_list('item_code', 'item_name').order_by('item_code', 'item_name').distinct())
    attrs = _item_attr_map(codes)

    out = []
    for ic, r in per.items():
        a = attrs.get(ic, {})
        if imported_only and not a.get('is_imported'):
            continue
        if fridge_only and not a.get('is_fridge'):
            continue
        if medicine_type and a.get('medicine_type') != medicine_type:
            continue
        qf = float(r['total_qty'] or 0)
        unit_cost = a.get('unit_cost')
        earliest = r['earliest']
        d2e = (earliest - today).days if earliest else None
        var = round(qf * unit_cost, 2) if unit_cost else None
        out.append({
            'item_code':   ic,
            'item_name':   names.get(ic, '') or a.get('name', ''),
            'total_qty':   qf,
            'batch_count': r['batch_count'],
            'branches':    sorted(br_by_item.get(ic, [])),
            'stores':      sorted(st_by_item.get(ic, [])),
            'earliest_expiry': earliest.isoformat() if earliest else None,
            'latest_expiry':   r['latest'].isoformat() if r['latest'] else None,
            'days_to_expiry':  d2e,
            'tier':        _expiry_tier(d2e),
            'unit_cost':   unit_cost,
            'pack_price':  a.get('pack_price'),
            'value_at_risk': var,
            'is_imported': a.get('is_imported', False),
            'is_fridge':   a.get('is_fridge', False),
            'origin':      a.get('origin', ''),
            'medicine_type': a.get('medicine_type', ''),
            'producer':    a.get('producer', ''),
        })

    key = sort or ('value_at_risk' if mode != 'expired' else 'total_qty')
    if key == 'expiry':
        out.sort(key=lambda x: (x['earliest_expiry'] or '9999-12-31', x['item_code']))
    else:
        out.sort(key=lambda x: (x.get(key) is None, -(x.get(key) or 0), x['item_code']))
    return out[:int(limit)]


def stock_expiry_stores(branch_codes=None):
    """Distinct (branch_code, store_code) present in the mirror — powers the store
    filter dropdown. Returns [{branch_code, store_code, is_quarantine, role, role_label}];
    closed stores are not offered."""
    from .models import StockExpiryBalance
    qs = StockExpiryBalance.objects.exclude(store_role=CLOSED)
    if branch_codes:
        qs = qs.filter(branch_code__in=list(branch_codes))
    seen = {}
    for bc, sc, role in qs.values_list('branch_code', 'store_code', 'store_role').order_by('branch_code', 'store_code', 'store_role').distinct():
        seen[(bc, sc)] = role or LIVE
    return sorted(
        [{'branch_code': bc, 'store_code': sc, 'is_quarantine': seen[(bc, sc)] in QUARANTINE_ROLES,
          'role': seen[(bc, sc)], 'role_label': ROLE_LABELS.get(seen[(bc, sc)], '')}
         for (bc, sc) in seen],
        key=lambda x: (x['branch_code'], x['store_code']),
    )


def stock_expiry_summary(branch_codes=None, store_codes=None, include_quarantine=False):
    """KPI cards for the FEFO tabs, from the mirror: value-at-risk + counts by band.

    The top-level keys cover live stock (plus 102/103/105 with include_quarantine). `buckets` gives
    one entry per store role (P-26) so the screens can show shelf risk apart from book residue.
    Closed stores are never counted anywhere.

    Two queries whatever the size of the mirror (perf Stage 3; was 37 queries and ~4 s of Python
    building full catalog rows nine times): the mirror grouped by item × store role × expiry band,
    and the catalog cost of those items. Every card is summed from those groups, so items, quantities
    and values are the same as summing each card on its own. Value at risk = per-item qty × catalog
    unit cost (0 when the item has no cost)."""
    import datetime as _d
    from collections import defaultdict
    from decimal import Decimal
    from django.db.models import Case, CharField, Sum, Value, When
    from apps.catalog.models import Item
    from .models import StockExpiryBalance

    today = _d.date.today()
    scope = StockExpiryBalance.objects.exclude(store_role=CLOSED)
    if branch_codes:
        scope = scope.filter(branch_code__in=list(branch_codes))
    if store_codes:
        scope = scope.filter(store_code__in=list(store_codes))

    def day(n):
        return today + _d.timedelta(days=n)

    band = Case(When(expiry_date__lt=today, then=Value('expired')),
                When(expiry_date__lt=day(30), then=Value('lt_30')),
                When(expiry_date__lt=day(90), then=Value('lt_90')),
                When(expiry_date__lt=day(180), then=Value('lt_180')),
                default=Value('later'), output_field=CharField())
    groups = list(scope.annotate(band=band).values_list('item_code', 'store_role', 'band')
                  .annotate(qq=Sum('qty')).order_by())

    base_roles = set(_roles(include_quarantine))
    cards = [LIVE + ':all', LIVE + ':expired', 'lt_30', 'lt_90', 'lt_180', 'expired']         + [r + ':all' for r in QUARANTINE_ROLES]
    per_item = {c: defaultdict(Decimal) for c in cards}      # card → {item_code: qty}
    for item_code, role, b, qq in groups:
        qq = qq or Decimal(0)
        hit = [role + ':all'] if role in QUARANTINE_ROLES or role == LIVE else []
        if role == LIVE and b == 'expired':
            hit.append(LIVE + ':expired')
        if role in base_roles and b != 'later':
            hit.append(b)
        for c in hit:
            per_item[c][item_code] += qq

    # Catalog cost of the items in scope — a sub-select rather than a list of thousands of codes.
    cost = {}
    if groups:
        in_scope = scope.values('item_code')
        for code, c in Item.objects.filter(softech_id__in=in_scope).values_list('softech_id', 'cost_price'):
            cost[code] = float(c) if c is not None else None

    def card(c):
        items = per_item[c]
        val = 0.0
        for code, qq in items.items():
            val += float(qq) * (cost.get(code) or 0)
        return {'items': len(items), 'qty': float(sum(items.values(), Decimal(0))),
                'value': round(val, 2)}

    b30, b90, b180 = card('lt_30'), card('lt_90'), card('lt_180')
    buckets = {LIVE: dict(card(LIVE + ':all'), expired=card(LIVE + ':expired'))}
    for role in QUARANTINE_ROLES:
        buckets[role] = card(role + ':all')
    for role, b in buckets.items():
        b['label'] = ROLE_LABELS[role]
    return {
        'buckets': buckets,
        'lt_30':  b30,
        'lt_90':  b90,
        'lt_180': b180,
        'expired': card('expired'),
        'total_at_risk_value': round(b30['value'] + b90['value'] + b180['value'], 2),
    }


# ── P-26: one at-risk definition (insights + forecasting read this) ──────────

def fefo_at_risk_lots(batches, daily_rate, today, within_days=180):
    """The one FEFO at-risk rule, per lot (C04 / P-28 §2.1). batches: [(expiry_date, qty, ref)] for ONE
    item at ONE location — `ref` names the lot and breaks expiry ties. Sales consume the earliest
    expiry first at `daily_rate` units/day; a lot expiring in d days sells min(qty, rate·d − already
    sold) and the rest is at risk. Expired lots and those beyond `within_days` are skipped.
    Returns [{ref, expiry, qty, days_left, sells_qty, at_risk_qty}] in FEFO order (unrounded)."""
    sold, out = 0.0, []
    for expiry, qty, ref in sorted(batches, key=lambda b: (b[0], b[2])):
        d = (expiry - today).days
        if d < 0 or d > within_days:
            continue
        sells = max(0.0, min(float(qty), daily_rate * d - sold))
        sold += sells
        out.append({'ref': ref, 'expiry': expiry, 'qty': float(qty), 'days_left': d,
                    'sells_qty': sells, 'at_risk_qty': float(qty) - sells})
    return out


def fefo_at_risk(batches, daily_rate, today, within_days=180):
    """Units that will expire before they sell. batches: [(expiry_date, qty)] for ONE item at ONE
    location — the sum of fefo_at_risk_lots (the same rule as rebalance.plan and the C04 worklist).
    Expired batches and those beyond `within_days` are not counted."""
    lots = fefo_at_risk_lots([(e, q, i) for i, (e, q) in enumerate(batches)], daily_rate, today, within_days)
    wasted = 0.0
    for lot in lots:
        wasted += lot['at_risk_qty']
    return round(wasted, 3)


def _daily_rates(pairs):
    """{(item_code, branch_code): units/day} from the latest demand run — qty_90d / 90, as rebalance."""
    from django.db.models import Max
    from apps.purchasing.models import ItemDemandMetrics
    latest = ItemDemandMetrics.objects.aggregate(m=Max('calc_date'))['m']
    if not latest or not pairs:
        return {}
    items = {i for i, _ in pairs}
    out = {}
    for ic, bc, q90 in (ItemDemandMetrics.objects.filter(calc_date=latest, item__softech_id__in=items)
                        .values_list('item__softech_id', 'branch__softech_branch_id', 'qty_90d')):
        out[(str(ic), str(bc))] = float(q90 or 0) / 90.0
    return out


def at_risk_by_branch(within_days=180, today=None, branch_codes=None, item_codes=None):
    """{branch_code: {'value': EGP, 'items': [(item_code, EGP), …] by value desc}} — live stock only,
    value at catalog unit cost (the same basis as the KPI cards)."""
    import datetime as _d
    from collections import defaultdict
    from .models import StockExpiryBalance
    from .expiry_audit import _item_attr_map

    today = today or _d.date.today()
    qs = StockExpiryBalance.objects.filter(store_role=LIVE, qty__gt=0, expiry_date__gte=today,
                                           expiry_date__lte=today + _d.timedelta(days=within_days))
    if branch_codes:
        qs = qs.filter(branch_code__in=list(branch_codes))
    if item_codes:
        qs = qs.filter(item_code__in=list(item_codes))
    grouped = defaultdict(list)
    for ic, bc, exp, q in qs.values_list('item_code', 'branch_code', 'expiry_date', 'qty'):
        grouped[(ic, bc)].append((exp, float(q)))
    rates = _daily_rates(set(grouped))
    costs = _item_attr_map(list({ic for ic, _ in grouped}))
    out = defaultdict(lambda: {'value': 0.0, 'items': []})
    for (ic, bc), batches in grouped.items():
        units = fefo_at_risk(batches, rates.get((ic, bc), 0.0), today, within_days)
        value = round(units * (costs.get(ic, {}).get('unit_cost') or 0), 2)
        if value <= 0:
            continue
        out[bc]['items'].append((ic, value))
        out[bc]['value'] = round(out[bc]['value'] + value, 2)
    for b in out.values():
        b['items'].sort(key=lambda x: (-x[1], x[0]))
    return dict(out)

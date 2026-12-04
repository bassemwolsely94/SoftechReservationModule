"""Needy-branch proposals (ISR network plan, phase 2): read-only open-claims helpers.

PG only, except `pending_softech_isrs`: one read-only SELECT on server 100. The open-claims helpers run a fixed,
small number of queries however many codes are asked.
"""
import logging
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.purchasing.models import IsrPush
from apps.supply.engine.commitments import OPEN_TRANSFER_STATUSES

logger = logging.getLogger(__name__)

_OPEN_ISR = (IsrPush.STATUS_PROPOSED, IsrPush.STATUS_APPROVED)
# Once a transfer is in SOFTECH (125) the donor's stock is already lowered: counting it again would double-subtract.
_OPEN_TRANSFER = tuple(s for s in OPEN_TRANSFER_STATUSES if s != 'sent_to_erp')


def _codes_in(lines, wanted):
    for ln in lines or []:
        c = str((ln or {}).get('itemcode', '')).strip()
        if c in wanted:
            yield c, ln


def open_to_branch(branch_code: str, codes: list[str]) -> set[str]:
    """Item codes already on their way to `branch_code`: a proposed/approved ISR (any kind), a recently pushed ISR
    (no ISR-issued mirror exists, so the freshness window stands in for "not yet issued"), a failed push whose
    SOFTECH outcome is unknown (inside the same window), or an open transfer request/draft (not yet sent to the
    ERP)."""
    from apps.purchasing.in_transit import max_age_days
    from apps.transfers.models import TransferRequestItem

    wanted = {str(c) for c in codes}
    if not wanted:
        return set()
    branch_code = str(branch_code)
    cutoff = timezone.now() - timedelta(days=max_age_days())
    found = set()
    pushes = IsrPush.objects.filter(dest_branchcode=branch_code).filter(
        Q(status__in=_OPEN_ISR) | Q(status=IsrPush.STATUS_PUSHED, pushed_at__gte=cutoff)
        # a push whose SOFTECH outcome is unknown may have landed: treat it as open until the window passes
        | Q(status=IsrPush.STATUS_FAILED, readback__outcome_unknown=True, created_at__gte=cutoff)
    ).values_list('lines_snapshot', flat=True)
    for lines in pushes:
        found.update(c for c, _ in _codes_in(lines, wanted))
    found.update(
        TransferRequestItem.objects.filter(
            request__requesting_branch__softech_branch_id=branch_code,
            request__status__in=_OPEN_TRANSFER, item__softech_id__in=wanted,
        ).values_list('item__softech_id', flat=True))
    return found


def open_outgoing(branch_code: str, codes: list[str]) -> dict[str, float]:
    """Qty `branch_code` has already promised to send, per item: open transfer lines it supplies plus its
    proposed/approved branch-to-HQ ISR returns plus those pushed inside the freshness window.
    Same open-transfer status set as open_to_branch (sent_to_erp is excluded)."""
    from apps.purchasing.in_transit import max_age_days
    from apps.transfers.models import TransferRequestItem

    wanted = {str(c) for c in codes}
    out: dict[str, float] = {}
    if not wanted:
        return out
    branch_code = str(branch_code)
    lines = TransferRequestItem.objects.filter(
        request__supplying_branch__softech_branch_id=branch_code,
        request__status__in=_OPEN_TRANSFER, item__softech_id__in=wanted,
    ).select_related('item')
    for li in lines:
        out[li.item.softech_id] = out.get(li.item.softech_id, 0.0) + float(li.effective_qty or 0)
    pushes = IsrPush.objects.filter(
        branchcode=branch_code, kind=IsrPush.KIND_BRANCH_TO_HQ,
    ).filter(
        Q(status__in=_OPEN_ISR) | Q(status=IsrPush.STATUS_PUSHED,
                                    pushed_at__gte=timezone.now() - timedelta(days=max_age_days()))
    ).values_list('lines_snapshot', flat=True)
    for snap in pushes:
        for c, ln in _codes_in(snap, wanted):
            out[c] = out.get(c, 0.0) + float(ln.get('itemqty') or 0)
    return out


# ── the needy branch's own pending ISR in SOFTECH (read-only) ───────────────────
_CHUNK = 500


class PendingIsrUnavailable(Exception):
    """The branch-ISR read on server 100 failed: nothing is created (fail closed)."""


def _digits(values) -> list[str]:
    return list(dict.fromkeys(v for v in (str(x).strip() for x in values or []) if re.fullmatch(r'\d+', v)))


def pending_softech_isrs(branch_codes: list[str], codes: list[str], *, exclude_isrs=()) -> dict:
    """{(branch_code, item_code): isrdocnumber}: items a needy branch already asked for in a SOFTECH ISR of its
    own (branchcode = the branch, approved or not) inside the freshness window. SOFTECH has no "issued" marker
    on stockisr, so the window stands in for it. `exclude_isrs` (the requests selected on the screen) are left
    out - those branches are requesters, not needy. One read-only SELECT per 500 codes; HQ ('100') never counts.
    Any failure raises PendingIsrUnavailable (only the exception class is logged)."""
    from apps.purchasing.in_transit import max_age_days
    branches = [b for b in _digits(branch_codes) if b != '100']
    items = _digits(codes)
    if not branches or not items:
        return {}
    skip_isrs = _digits(exclude_isrs)
    cutoff = timezone.localtime(timezone.now()).replace(tzinfo=None) - timedelta(days=max(1, int(max_age_days())))
    b_ph = ','.join('?' for _ in branches)                       # placeholders only: every value is bound
    not_in = f' AND m.isrdocnumber NOT IN ({",".join("?" for _ in skip_isrs)})' if skip_isrs else ''
    out: dict[tuple, str] = {}
    conn = cur = None
    try:
        from config.sybase import get_sybase_connection
        conn = get_sybase_connection()
        cur = conn.cursor()
        for i in range(0, len(items), _CHUNK):
            chunk = items[i:i + _CHUNK]
            i_ph = ','.join('?' for _ in chunk)
            cur.execute(
                'SELECT m.branchcode, l.itemcode, m.isrdocnumber FROM stockisrm m, stockisr l '
                'WHERE l.isrdocnumber = m.isrdocnumber '
                f'AND m.branchcode IN ({b_ph}) AND l.itemcode IN ({i_ph}) AND m.docdate >= ?{not_in} '
                'ORDER BY m.isrdocnumber',
                [*branches, *chunk, cutoff, *[int(n) for n in skip_isrs]])
            for r in cur.fetchall():                             # ascending: the newest ISR wins
                out[(str(r[0]).strip(), str(r[1]).strip())] = str(int(r[2]))
    except Exception as exc:
        logger.warning('pending branch ISR read failed: %s', type(exc).__name__)
        raise PendingIsrUnavailable() from None
    finally:
        for h in (cur, conn):
            try:
                if h is not None:
                    h.close()
            except Exception:                                    # closing must never mask the real outcome
                pass
    return out


# ── creating the proposals ──────────────────────────────────────────────────────
_REASON_AR = {
    'exists': 'مقترح بالفعل',
    'excess_changed': 'الفائض تغيّر',
    'no_lines': 'لا أسطر',
    'pending_isr': 'طلب الفرع مفتوح في SOFTECH',
}


_INTEGRITY_AR = 'تعذّر إنشاء المقترح — يوجد مقترح مفتوح لنفس المسار'


def skip_counts(skipped) -> dict:
    """{reason: n} - what the views log instead of the whole (possibly long) skipped list."""
    out: dict[str, int] = {}
    for s in skipped:
        out[s['reason']] = out.get(s['reason'], 0) + 1
    return out


def _whole(x) -> int:
    """Round DOWN to whole units (the 1e-9 absorbs float noise such as 6.999999999)."""
    return int(max(0.0, float(x or 0.0)) + 1e-9)


def create_needy_proposals(snap, months, *, fill=None, basis='requested', source_ref: str, source_label: str,
                           created_by=None) -> dict:
    """Turn the network plan's moves to NEEDY branches (short of an item they did not request) into proposals:
      HQ part     -> one PROPOSED IsrPush per needy branch (hq_to_branch, route_tag 'needy', planner 'needy');
      donor part  -> one DRAFT TransferRequest per (donor, needy branch), vehicle left blank (manual).
    PG only - no SOFTECH write; the usual approve / push (ISR tab) and prepare / approve (transfers) do that later.
    Never supersedes an older draft: a live needy draft on the route makes that branch's HQ part `route_busy`.
    Donor lines are capped by what the donor can still give (plan excess minus what it already promised in open
    drafts / returns and what earlier pairs of this call took). Requesters are never touched.
    The whole call is one transaction: a failure part-way rolls back everything it made.
    Items the needy branch already asked for in its own SOFTECH ISR are skipped (`pending_isr`); a failed read
    of those raises PendingIsrUnavailable before anything is created.
    Returns {'isr': [...], 'transfers': [...], 'skipped': [...]}; each skipped row carries branch, donor, code,
    name, reason and an Arabic `detail`."""
    from django.db import IntegrityError, transaction

    from apps.audit.models import AuditLog
    from apps.branches.models import Branch
    from apps.catalog.models import Item
    from apps.purchasing import isr_guards, isr_writer
    from apps.purchasing.isr_fulfillment import _hq
    from apps.purchasing.models import DemandCalculationRun
    from apps.purchasing.network_plan import plan_network
    from apps.transfers.models import TransferRequest, TransferRequestItem, TransferRequestMessage

    plan = plan_network(snap, months, fill, basis)
    fill_v = float(fill if fill is not None else months)
    staff = getattr(created_by, 'staff_profile', None) if created_by is not None else None
    run_id = snap.get('run_id') or None
    if run_id and not DemandCalculationRun.objects.filter(id=run_id).exists():
        run_id = None

    # what the plan wants, in plan order: HQ part per needy branch, donor part per (donor, needy branch)
    hq_want: dict[str, list] = {}
    pair_want: dict[tuple, list] = {}
    excess: dict[tuple, float] = {}                   # (donor, code) -> the plan's excess
    for it in plan['items']:
        code = it['code']
        for b in it['needy']:
            row = it['rows'][b]
            q = _whole(row['from_hq'])
            if q > 0:
                hq_want.setdefault(b, []).append((code, q))
            for d, give in row['from_donors'].items():
                g = _whole(give)
                if g > 0:
                    pair_want.setdefault((d, b), []).append((code, g))
                    excess[(d, code)] = float(it['rows'][d]['excess'])
    needy_codes = list(dict.fromkeys([*hq_want, *(b for _d, b in pair_want)]))
    # the needy branch's own open ISR in SOFTECH: read once, before the transaction; a failed read raises
    all_codes = list(dict.fromkeys([c for ls in hq_want.values() for c, _q in ls]
                                   + [c for ls in pair_want.values() for c, _q in ls]))
    pending = pending_softech_isrs(needy_codes, all_codes, exclude_isrs=list(snap.get('isr_numbers') or []))

    out = {'isr': [], 'transfers': [], 'skipped': []}
    names = snap.get('names') or {}

    def skip(b, d, code, reason, detail=None):
        out['skipped'].append({'branch': b, 'donor': d, 'code': code, 'name': names.get(code, ''), 'reason': reason,
                               'detail': detail or _REASON_AR.get(reason, reason)})

    def pending_detail(b, code):
        isr = pending.get((b, code))
        return f'طلب الفرع مفتوح في SOFTECH #{isr}' if isr else None

    def audit(obj, b, d, lines):
        AuditLog.log('needy_proposal_created', user=staff, obj=obj, note=source_ref[:255],
                     extra={'branch': b, 'donor': d, 'lines': [[c, q] for c, q in lines]})

    with transaction.atomic():
        branches = {x.softech_branch_id: x for x in Branch.objects.filter(
            softech_branch_id__in={*needy_codes, *(d for d, _b in pair_want)}).order_by('pk')}
        # serialise concurrent calls: lock the needy AND donor branches (one pk-sorted statement) before reading
        # the open claims - donors' promised excess is read below, so two calls must not share a donor unlocked
        list(Branch.objects.select_for_update().filter(
            pk__in=[x.pk for x in branches.values()]).order_by('pk').values_list('pk', flat=True))
        items = {i.softech_id: i for i in Item.objects.filter(
            softech_id__in={c for ls in [*hq_want.values(), *pair_want.values()] for c, _q in ls})}

        # drop what is already on its way to each needy branch
        wanted_by = {b: [c for c, _q in hq_want.get(b, [])]
                     + [c for (_d, bb), ls in pair_want.items() if bb == b for c, _q in ls]
                     for b in needy_codes}
        on_way = {b: open_to_branch(b, wanted_by[b]) if b in branches else set() for b in needy_codes}

        # ── HQ part
        for b, want in hq_want.items():
            if b not in branches:
                for c, _q in want:
                    skip(b, None, c, 'no_lines')
                continue
            todo = []
            for c, q in want:
                if pending_detail(b, c):
                    skip(b, None, c, 'pending_isr', pending_detail(b, c))
                elif c in on_way[b]:
                    skip(b, None, c, 'exists')
                else:
                    todo.append((c, q))
            if not todo:
                continue
            busy = isr_guards.live_on_route(IsrPush.KIND_HQ_TO_BRANCH, _hq(), b, tag='needy').first()
            if busy is not None:
                detail = f'يوجد مقترح احتياج مفتوح #{busy.pk} لنفس الفرع — راجعه أو ألغه أولاً'
                for c, _q in todo:
                    skip(b, None, c, 'route_busy', detail)
                continue
            lines = isr_writer.build_items_plan(_hq(), todo)
            kept = {str(ln['itemcode']) for ln in lines}
            for c, _q in todo:
                if c not in kept:
                    skip(b, None, c, 'no_lines')
            if not lines:
                continue
            note = (f'{source_label}: احتياج فرع {b} (لم يطلبها) من الرئيسي. التغطية {float(months):g} شهر، '
                    f'هدف التعبئة {fill_v:g}، الأرصدة {snap.get("taken_at")}.')
            try:
                with transaction.atomic():
                    push = isr_writer._persist_proposal(
                        source=_hq(), dest=b, kind=IsrPush.KIND_HQ_TO_BRANCH, lines=lines, run_id=run_id,
                        created_by=created_by, coverage_months=months, params={'source': source_ref},
                        notes=note, planner='needy', route_tag='needy')
            except (isr_guards.GuardError, IntegrityError) as exc:
                # a GuardError carries its own Arabic message; a DB error never reaches the user
                detail = str(exc) if isinstance(exc, isr_guards.GuardError) else _INTEGRITY_AR
                for ln in lines:
                    skip(b, None, str(ln['itemcode']), 'route_busy', detail)
                continue
            qty = sum(float(ln['itemqty']) for ln in lines)
            out['isr'].append({'branch': b, 'id': push.id, 'line_count': push.line_count, 'qty': qty})
            audit(push, b, None, [(ln['itemcode'], ln['itemqty']) for ln in lines])

        # ── donor part
        taken: dict[tuple, float] = {}                # (donor, code) -> given by earlier pairs of this call
        outgoing: dict[str, dict] = {}
        for (d, b), want in pair_want.items():
            if b not in branches or d not in branches:
                for c, _q in want:
                    skip(b, d, c, 'no_lines')
                continue
            if d not in outgoing:
                outgoing[d] = open_outgoing(d, [c for (dd, _bb), ls in pair_want.items() if dd == d
                                                for c, _q in ls])
            todo = []
            for c, give in want:
                if pending_detail(b, c):
                    skip(b, d, c, 'pending_isr', pending_detail(b, c))
                    continue
                if c in on_way[b]:
                    skip(b, d, c, 'exists')
                    continue
                if c not in items:
                    skip(b, d, c, 'no_lines')
                    continue
                room = excess[(d, c)] - taken.get((d, c), 0.0) - outgoing[d].get(c, 0.0)
                q = min(give, _whole(room))
                if q <= 0:
                    skip(b, d, c, 'excess_changed')
                    continue
                todo.append((c, q))
            if not todo:
                continue
            tr = TransferRequest.objects.create(
                requesting_branch=branches[b], supplying_branch=branches[d], status='draft', created_by=staff,
                source_kind='isr_plan', source_ref=source_ref[:60],
                notes=f'{source_label}: فرع {b} محتاج (لم يطلبها) — من فائض فرع {d}.')
            for c, q in todo:
                TransferRequestItem.objects.create(request=tr, item=items[c], quantity=q,
                                                   notes='خطة الشبكة — احتياج')
                taken[(d, c)] = taken.get((d, c), 0.0) + q
            TransferRequestMessage.log_system(
                tr, f'أُنشئت المسودة من خطة الشبكة ({source_label}) — '
                    f'بانتظار التجهيز والاعتماد في مسار التحويلات')
            out['transfers'].append({'donor': d, 'branch': b, 'id': tr.id, 'request_number': tr.request_number,
                                     'line_count': len(todo), 'qty': sum(q for _c, q in todo)})
            audit(tr, b, d, todo)
    return out

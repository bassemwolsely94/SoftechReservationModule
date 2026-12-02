"""
تقرير إعادة التوزيع وتعديلات سوفتك — finance report across ALL claims for a date range
(spec docs/superpowers/specs/2026-12-02-insurance-reallocation-report-design.md).

READ-ONLY and our DB only: claims, exclusions, manual additions, the MotalbaCache mirror and the
SOFTECH edit-run audit rows we already keep. It never opens a SOFTECH connection.

Sections
  moved       an exclusion on claim A + a manual add (simple InsuranceClaimManualRx or a detailed
              is_manual prescription) of the same receipt (docnumber, branch) on claim B ≠ A.
  removed     exclusions not paired with a re-add on another claim.
  added       manual adds not paired with an exclusion on another claim.
  edits       SoftechRepriceRun / SoftechDateEditRun / SoftechLineEditRun.

Period: mode='action' (default) = when the action was made (excluded_at / added_at / the
detailed add's audit time / an edit's applied or reverted time); mode='claim_period' = the
claim's period overlaps the range. Pairing looks at ALL exclusions / adds of the same receipt
(any time), so a move whose other half fell outside the range still shows as moved; a moved row
is listed when either half is in the range.

Query count does not grow with rows: every lookup is one bulk query over the whole row set.
"""
import io
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone

from .line_overlay import active_date_overlays_bulk, effective_docdate, rx_key
from .models import (InsuranceAuditEvent, InsuranceClaim, InsuranceClaimExclusion, InsuranceClaimLine,
                     InsuranceClaimManualRx, InsuranceClaimPrescription, InsuranceClaimSupplement,
                     InsuranceClient, InsuranceSubClient, MotalbaCache, SoftechDateEditRun,
                     SoftechLineEditRun, SoftechRepriceRun)
from .receipt_search import _who, group_receipts

MODE_ACTION = 'action'
MODE_CLAIM_PERIOD = 'claim_period'
MODES = (MODE_ACTION, MODE_CLAIM_PERIOD)

MONEY_FIELDS = ('local_before', 'imported_before', 'tarsia_before', 'gross_before',
                'local_discount', 'imported_discount', 'tarsia_discount', 'total_discount', 'net_after')
TOTAL_FIELDS = ('gross_before', 'total_discount', 'net_after')

POSITION_LABEL = {'before': 'ملحق سابق', 'after': 'ملحق لاحق', 'date': 'يوم محدد'}
SUPPLEMENT_FOR_POSITION = {'before': 'before_claim', 'after': 'after_claim', 'date': 'within_claim'}
ORIGIN_LABEL = {'import': 'استيراد', 'resync': 'مزامنة', 'manual': 'يدوي'}
STATUS_LABEL = {'preview': 'معاينة', 'applying': 'جارٍ التطبيق', 'applied': 'مُطبَّق',
                'reverted': 'مُتراجَع', 'failed': 'فشل'}


# ── helpers ─────────────────────────────────────────────────────────────────────

def _bounds(date_from, date_to):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
    end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
    return start, end


def _in(dt, start, end):
    return dt is not None and start <= dt < end


def _claim_overlaps(claim, date_from, date_to):
    return claim is not None and claim.period_from <= date_to and claim.period_to >= date_from


def _iso(d):
    return d.isoformat() if d else None


def _local(dt):
    return timezone.localtime(dt).strftime('%Y-%m-%d %H:%M') if dt else ''


def _money(obj):
    return {f: Decimal(str(getattr(obj, f, 0) or 0)) for f in MONEY_FIELDS}


def _claim_side(claim):
    sub = claim.subclient
    return {
        'claim_id': claim.id, 'claim_number': claim.claim_number,
        'client': sub.client.name if sub and sub.client_id else '',
        'subclient': sub.name if sub else '',
        'period': f'{_iso(claim.period_from)} → {_iso(claim.period_to)}',
        'pcts': (f'{claim.applied_local_disc_pct}% / {claim.applied_imported_disc_pct}% / '
                 f'{claim.applied_tarsia_disc_pct}%'),
    }


class _Add:
    """One manual addition (simple ManualRx or detailed is_manual prescription), normalised."""
    __slots__ = ('obj', 'kind', 'claim', 'at', 'by', 'reason', 'position', 'print_date', 'billing_group',
                 'personcode', 'warning')

    def __init__(self, obj, kind, at):
        self.obj, self.kind, self.claim, self.at = obj, kind, obj.claim, at
        self.billing_group = obj.billing_group.name if obj.billing_group_id else ''
        self.by = _who(obj.added_by)
        self.personcode = obj.softech_personcode or ''
        if kind == 'simple':
            self.reason, self.position, self.print_date = obj.reason or '', obj.position, obj.print_date
            self.warning = obj.original_client_warning or ''
        else:
            self.reason, self.position = obj.manual_reason or '', obj.manual_position
            self.print_date, self.warning = obj.manual_print_date, ''

    @property
    def key(self):
        return rx_key(self.obj.softech_docnumber, self.obj.softech_branchcode)


# ── data ────────────────────────────────────────────────────────────────────────

def collect_reallocations(date_from, date_to, mode=MODE_ACTION, claim_ids=None) -> dict:
    """Pure data, our DB only. See module docstring."""
    if mode not in MODES:
        raise ValueError(f'mode must be one of {MODES}')
    start, end = _bounds(date_from, date_to)
    claim_ids = [int(c) for c in claim_ids] if claim_ids else None
    overlap = Q(period_from__lte=date_to, period_to__gte=date_from)

    # 1. the receipts touched in range ------------------------------------------------------
    excl_qs = InsuranceClaimExclusion.objects.all()
    simple_qs = InsuranceClaimManualRx.objects.filter(is_excluded=False)
    if mode == MODE_ACTION:
        excl_qs = excl_qs.filter(excluded_at__gte=start, excluded_at__lt=end)
        simple_qs = simple_qs.filter(added_at__gte=start, added_at__lt=end)
        audit_q = InsuranceAuditEvent.objects.filter(action='manual_add', target_type='prescription',
                                                     at__gte=start, at__lt=end)
        if claim_ids:
            audit_q = audit_q.filter(claim_id__in=claim_ids)
        detailed_refs = set(audit_q.values_list('claim_id', 'target_ref'))
        detailed_keys = set(InsuranceClaimPrescription.objects
                            .filter(is_manual=True, claim_id__in={c for c, _ in detailed_refs},
                                    softech_docnumber__in={r for _, r in detailed_refs})
                            .values_list('claim_id', 'softech_docnumber', 'softech_branchcode'))
        detailed_keys = {k for k in detailed_keys if (k[0], k[1]) in detailed_refs}
    else:
        claim_filter = InsuranceClaim.objects.filter(overlap).values('pk')
        excl_qs = excl_qs.filter(prescription__claim_id__in=claim_filter)
        simple_qs = simple_qs.filter(claim_id__in=claim_filter)
        detailed_keys = set(InsuranceClaimPrescription.objects
                            .filter(is_manual=True, claim_id__in=claim_filter)
                            .values_list('claim_id', 'softech_docnumber', 'softech_branchcode'))
    if claim_ids:
        excl_qs = excl_qs.filter(prescription__claim_id__in=claim_ids)
        simple_qs = simple_qs.filter(claim_id__in=claim_ids)
    # simple manual adds later dropped (is_excluded) -> «حُذف فقط». The manual-rx update view records
    # no audit event for the drop, so the action time is added_at.
    dropped_qs = InsuranceClaimManualRx.objects.filter(is_excluded=True)
    if mode == MODE_ACTION:
        dropped_qs = dropped_qs.filter(added_at__gte=start, added_at__lt=end)
    else:
        dropped_qs = dropped_qs.filter(claim_id__in=InsuranceClaim.objects.filter(overlap).values('pk'))
    if claim_ids:
        dropped_qs = dropped_qs.filter(claim_id__in=claim_ids)
        detailed_keys = {k for k in detailed_keys if k[0] in claim_ids}

    in_excl = set(excl_qs.values_list('pk', flat=True))
    in_simple = set(simple_qs.values_list('pk', flat=True))
    in_dropped = set(dropped_qs.values_list('pk', flat=True))
    keys = set(excl_qs.values_list('prescription__softech_docnumber', 'prescription__softech_branchcode'))
    keys |= set(simple_qs.values_list('softech_docnumber', 'softech_branchcode'))
    keys |= set(dropped_qs.values_list('softech_docnumber', 'softech_branchcode'))
    keys |= {(d, b) for _, d, b in detailed_keys}
    keys = {rx_key(d, b) for d, b in keys}
    docnos = {k[0] for k in keys}

    # 2. everything about those receipts (any time, any claim) — one query each --------------
    rxs = [r for r in InsuranceClaimPrescription.objects
           .filter(softech_docnumber__in=docnos)
           .select_related('claim__subclient__client', 'exclusion__excluded_by__user', 'added_by__user', 'billing_group')
           .order_by('claim__period_from', 'claim_id', 'id')
           if rx_key(r.softech_docnumber, r.softech_branchcode) in keys]
    simples = [m for m in InsuranceClaimManualRx.objects
               .filter(softech_docnumber__in=docnos)
               .select_related('claim__subclient__client', 'added_by__user', 'billing_group')
               .order_by('claim__period_from', 'claim_id', 'id')
               if rx_key(m.softech_docnumber, m.softech_branchcode) in keys]
    cache = [c for c in MotalbaCache.objects.filter(docnumber__in=docnos).order_by('docdate', 'motalbano')
             if rx_key(c.docnumber, c.branchcode) in keys]
    receipts = {rx_key(g['docnumber'], g['branch']): g for g in group_receipts(rxs, simples, cache)}

    detailed_rx = [r for r in rxs if r.is_manual and getattr(r, 'exclusion', None) is None]
    detailed_at = {}
    # The manual_add audit event stores only the docnumber (target_ref), not the branch, so two
    # same-numbered receipts of different branches added to ONE claim share the latest time.
    if detailed_rx:
        for claim_id, ref, at in (InsuranceAuditEvent.objects
                                  .filter(action='manual_add', target_type='prescription',
                                          claim_id__in={r.claim_id for r in detailed_rx},
                                          target_ref__in={r.softech_docnumber for r in detailed_rx})
                                  .order_by('at').values_list('claim_id', 'target_ref', 'at')):
            detailed_at[(claim_id, ref)] = at          # latest wins

    exclusions = [r for r in rxs if getattr(r, 'exclusion', None) is not None]
    adds = ([_Add(m, 'simple', m.added_at) for m in simples if not m.is_excluded]
            + [_Add(r, 'detailed', detailed_at.get((r.claim_id, r.softech_docnumber))) for r in detailed_rx])
    in_detailed = {(c, rx_key(d, b)) for c, d, b in detailed_keys}

    def add_in_range(a):
        if a.kind == 'simple':
            return a.obj.pk in in_simple
        return (a.claim.id, a.key) in in_detailed

    all_claim_ids = {r.claim_id for r in rxs} | {m.claim_id for m in simples}
    date_ov = active_date_overlays_bulk(all_claim_ids)
    supplements = defaultdict(list)
    for s in (InsuranceClaimSupplement.objects.filter(claim_id__in=all_claim_ids, is_excluded=False)
              .order_by('sort_order', 'id')):
        supplements[s.claim_id].append(s)
    personcodes = {r.softech_personcode for r in rxs if r.softech_personcode}
    personcodes |= {m.softech_personcode for m in simples if m.softech_personcode}
    personcodes |= {c.personcode for c in cache if c.personcode}
    pc_label = {}
    for pc, name in InsuranceClient.objects.filter(softech_personcode__in=personcodes) \
            .values_list('softech_personcode', 'name'):
        pc_label[pc] = name
    for pc, name, cname in InsuranceSubClient.objects.filter(softech_personcode__in=personcodes) \
            .values_list('softech_personcode', 'name', 'client__name'):
        pc_label[pc] = f'{cname} / {name}'

    # 3. pair moves -------------------------------------------------------------------------
    ex_by_key, add_by_key = defaultdict(list), defaultdict(list)
    for r in exclusions:
        ex_by_key[rx_key(r.softech_docnumber, r.softech_branchcode)].append(r)
    for a in adds:
        add_by_key[a.key].append(a)

    moved, removed, added = [], [], []
    for key in sorted(keys):
        xs = sorted(ex_by_key.get(key, []), key=lambda r: r.exclusion.excluded_at)
        ys = sorted(add_by_key.get(key, []), key=lambda a: (a.at is None, a.at or start))
        used = set()
        for a in ys:
            cands = [x for x in xs if x.pk not in used and x.claim_id != a.claim.id]
            if not cands:
                if add_in_range(a):
                    added.append((None, a))
                continue
            before = [x for x in cands if a.at is None or x.exclusion.excluded_at <= a.at]
            x = before[-1] if before else cands[0]
            used.add(x.pk)
            if x.exclusion.pk in in_excl or add_in_range(a):
                moved.append((x, a))
        for x in xs:
            if x.pk not in used and x.exclusion.pk in in_excl:
                removed.append((x, None))

    def row(x, a):
        src = a.obj if a is not None else x
        key = rx_key(src.softech_docnumber, src.softech_branchcode)
        rec = receipts.get(key, {'appearances': [], 'softech': []})
        claim = a.claim if a is not None else x.claim
        eff = effective_docdate(src, date_ov.get(claim.id))
        if eff == src.softech_docdate and a is not None and x is not None:
            eff = effective_docdate(src, date_ov.get(x.claim_id))
        softech = rec['softech']
        personcode = (a.personcode if a is not None else '') or (x.softech_personcode if x is not None else '')
        motalba_pcs = sorted({s['personcode'] for s in softech if s['personcode']})
        ppcs = sorted({c.ppersoncode for c in cache
                       if rx_key(c.docnumber, c.branchcode) == key and c.ppersoncode})
        others = [f"{ap['claim_number']} ({'نشطة' if ap['active'] else 'مستثناة'} · "
                  f"{ORIGIN_LABEL.get(ap['origin'], ap['origin'])})"
                  for ap in rec['appearances']
                  if ap['claim_id'] not in {getattr(x, 'claim_id', None), getattr(a and a.claim, 'id', None)}]
        out = {
            'docnumber': src.softech_docnumber, 'branch': src.softech_branchcode or '',
            'doccode': getattr(src, 'softech_doccode', '') or '',
            'patient': src.patient_name or '',
            'softech_patient': (src.softech_patient_name if (src.softech_patient_name or '')
                                != (src.patient_name or '') else ''),
            'softech_date': src.softech_docdate, 'effective_date': eff,
            'month_changed': bool(eff and src.softech_docdate
                                  and (eff.year, eff.month) != (src.softech_docdate.year, src.softech_docdate.month)),
            'motalba_nos': ', '.join(str(n) for n in sorted({s['motalbano'] for s in softech})),
            'softech_personcode': personcode or ', '.join(motalba_pcs),
            'softech_ppersoncode': ', '.join(ppcs),
            'softech_client': ', '.join(pc_label[p] for p in sorted({personcode, *motalba_pcs} - {''})
                                        if p in pc_label),
            'from': _claim_side(x.claim) if x is not None else None,
            'to': _claim_side(a.claim) if a is not None else None,
            'billing_group': a.billing_group if a is not None else '',
            'placement': '', 'print_date': None, 'supplement': '',
            **_money(src),
            'pcts': _claim_side(claim)['pcts'],
            'excluded_reason': x.exclusion.reason if x is not None else '',
            'excluded_by': _who(x.exclusion.excluded_by) if x is not None else '',
            'excluded_at': x.exclusion.excluded_at if x is not None else None,
            'from_net': Decimal(str(x.net_after or 0)) if (x is not None and a is not None) else None,
            'add_reason': a.reason if a is not None else '',
            'added_by': a.by if a is not None else '',
            'added_at': a.at if a is not None else None,
            'add_kind': ({'simple': 'إضافة يدوية (إجمالى)', 'detailed': 'إضافة يدوية (تفصيلية)'}[a.kind]
                         if a is not None else ''),
            'warning': a.warning if a is not None else '',
            'also_in': ' · '.join(others),
        }
        if a is not None:
            pos = a.position or ''
            out['placement'] = POSITION_LABEL.get(pos, pos)
            out['print_date'] = a.print_date
            want = SUPPLEMENT_FOR_POSITION.get(pos)
            labels = [f'{s.supplement_number} {s.label}'.strip() for s in supplements.get(a.claim.id, [])
                      if s.supplement_type == want and (pos != 'date' or s.print_date == a.print_date)]
            out['supplement'] = ' · '.join(labels)
        return out

    dropped_rows = []
    for mrx in simples:
        if mrx.pk in in_dropped:
            r = row(None, _Add(mrx, 'simple', mrx.added_at))
            r['from'], r['to'] = r['to'], None
            r['excluded_reason'] = 'أُضيفت يدوياً ثم أُلغيت'
            r['excluded_at'] = mrx.added_at
            dropped_rows.append(r)
    sections = {
        'moved': [row(x, a) for x, a in moved],
        'removed': [row(x, None) for x, _ in removed] + dropped_rows,
        'added': [row(None, a) for _, a in added],
    }
    edits = _collect_edits(start, end, date_from, date_to, mode, claim_ids)
    return {'date_from': date_from, 'date_to': date_to, 'mode': mode,
            **sections, 'edits': edits, 'summary': _summary(sections, edits)}


def _collect_edits(start, end, date_from, date_to, mode, claim_ids):
    def scope(qs, revert_fields):
        if mode == MODE_ACTION:
            q = Q(applied_at__gte=start, applied_at__lt=end)
            for f in revert_fields:
                q |= Q(**{f'{f}__gte': start, f'{f}__lt': end})
            qs = qs.filter(q)
        else:
            qs = qs.filter(claim__period_from__lte=date_to, claim__period_to__gte=date_from)
        if claim_ids:
            qs = qs.filter(claim_id__in=claim_ids)
        return qs

    # both modes list only edits that reached SOFTECH: applied or reverted (no preview/applying/failed)
    done = ['applied', 'reverted']
    reprice = list(scope(SoftechRepriceRun.objects.filter(status__in=done),
                         ['reverted_at'])
                   .select_related('claim', 'applied_by__user').prefetch_related('edits').order_by('applied_at', 'id'))
    dates = list(scope(SoftechDateEditRun.objects.filter(status__in=done), ['reverted_at', 'overlay_reverted_at'])
                 .select_related('claim', 'applied_by__user').order_by('applied_at', 'id'))
    lines = list(scope(SoftechLineEditRun.objects.filter(status__in=done), ['softech_reverted_at', 'overlay_reverted_at'])
                 .select_related('claim', 'applied_by__user', 'softech_reverted_by__user', 'overlay_reverted_by__user')
                 .order_by('applied_at', 'id'))

    codes = set()
    for run in lines:
        for op in run.ops or []:
            codes |= {str(op.get(k) or '').strip() for k in ('itemcode', 'from', 'to')}
    codes.discard('')
    names = dict(InsuranceClaimLine.objects.filter(softech_itemcode__in=codes)
                 .order_by().values_list('softech_itemcode', 'item_name').distinct()) if codes else {}

    def nm(code):
        code = str(code or '').strip()
        return f'{code} {names.get(code, "")}'.strip()

    out = []

    def base(run, kind):
        return {'kind': kind, 'id': run.pk, 'docnumber': run.docnumber, 'branch': run.branchcode,
                'doccode': run.doccode, 'claim_number': run.claim.claim_number if run.claim else '',
                'status': STATUS_LABEL.get(run.status, run.status), 'nodes': ' / '.join(run.nodes or []),
                'applied_by': _who(run.applied_by), 'applied_at': run.applied_at,
                'reason': run.reason or '', 'error': (run.error or '')[:300],
                'reverted_by': '', 'reverted_at': None, 'overlay': '', 'overlay_reverted_at': None,
                'net_delta': None}

    for run in reprice:
        d = base(run, 'تعديل سعر')
        edits = [e for e in run.edits.all() if e.node == 'HQ']
        items = [f"{nm(e.row_key.get('itemcode'))}: {e.before}→{e.after}" for e in edits
                 if e.table == 'stktrans' and e.field == 'itemsaleprice']
        tot = [f'{e.field}: {e.before}→{e.after}' for e in edits if e.table == 'stktransm']
        d.update(before_after=' · '.join(items) or ' · '.join(f'{nm(k)}→{v}' for k, v in (run.new_prices or {}).items()),
                 details=' · '.join(tot), net_delta=Decimal(str(run.net_delta or 0)),
                 reverted_at=run.reverted_at, overlay='—')
        out.append(d)
    for run in dates:
        d = base(run, 'تعديل تاريخ')
        d.update(before_after=f'{_iso(run.old_date)} → {_iso(run.new_date)}',
                 details=' · '.join(f"مطالبة {m.get('motalbano')}: {m.get('docdate')}"
                                    for m in (run.motalba_old_dates or []) if isinstance(m, dict)),
                 reverted_at=run.reverted_at, overlay_reverted_at=run.overlay_reverted_at,
                 overlay='نشط' if run.overlay_active else 'مُسترجَع')
        out.append(d)
    op_label = {'replace': 'استبدال', 'omit': 'حذف', 'add': 'إضافة'}
    for run in lines:
        d = base(run, 'تعديل بنود')
        parts = []
        for op in run.ops or []:
            k = op.get('op')
            if k == 'replace':
                parts.append(f"{op_label[k]} {nm(op.get('from'))} ← {nm(op.get('to'))} "
                             f"(كمية {op.get('old_qty', '')}→{op.get('qty', '')}، "
                             f"سعر {op.get('old_price', '')}→{op.get('price', '')})")
            elif k in op_label:
                parts.append(f"{op_label[k]} {nm(op.get('itemcode'))}"
                             + (f" (كمية {op.get('qty')}، سعر {op.get('price')})" if k == 'add' else ''))
        totals = ' · '.join(f"{v.get('net')}" for v in (run.overlay_rx_values or {}).values()
                            if isinstance(v, dict) and v.get('net') is not None)
        d.update(before_after=' · '.join(parts), details=(f'الصافى بعد: {totals}' if totals else ''),
                 net_delta=Decimal(str(run.net_delta or 0)),
                 reverted_by=_who(run.softech_reverted_by) or _who(run.overlay_reverted_by),
                 reverted_at=run.softech_reverted_at, overlay_reverted_at=run.overlay_reverted_at,
                 overlay='نشط' if run.overlay_active else 'مُسترجَع')
        out.append(d)
    out.sort(key=lambda d: (d['applied_at'] or start, d['kind'], d['id']))
    return out


def _summary(sections, edits):
    def zero():
        return {'count': 0, **{f: Decimal('0') for f in TOTAL_FIELDS}}

    per_section = {name: zero() for name in sections}
    per_claim = defaultdict(lambda: {'from': zero(), 'to': zero()})
    per_branch = defaultdict(zero)
    grand = zero()

    def bump(t, r):
        t['count'] += 1
        for f in TOTAL_FIELDS:
            t[f] += r[f]

    for name, rows in sections.items():
        for r in rows:
            bump(per_section[name], r)
            bump(per_branch[r['branch']], r)
            bump(grand, r)
            if r['from']:
                bump(per_claim[r['from']['claim_number']]['from'], r)
            if r['to']:
                bump(per_claim[r['to']['claim_number']]['to'], r)
    edit_counts = defaultdict(int)
    for e in edits:
        edit_counts[e['kind']] += 1
    return {'sections': per_section, 'claims': dict(sorted(per_claim.items())),
            'branches': dict(sorted(per_branch.items())), 'grand': grand, 'edits': dict(edit_counts),
            'edit_net_delta': sum((e['net_delta'] or Decimal('0')) for e in edits)}


# ── Excel ───────────────────────────────────────────────────────────────────────

SECTION_TITLES = {'moved': 'روشتات منقولة بين المطالبات', 'removed': 'روشتات مستبعدة فقط',
                  'added': 'روشتات مضافة فقط'}

MOVE_COLUMNS = [
    ('م', 6), ('رقم الإيصال', 12), ('الفرع', 16), ('كود المستند', 8), ('اسم المريض', 24),
    ('اسم المريض (سوفتك)', 24), ('تاريخ الصرف (سوفتك)', 12), ('التاريخ الفعلي', 12), ('تغيّر الشهر', 9),
    ('مطالبة سوفتك', 12), ('كود عميل سوفتك', 12), ('كود المريض (سوفتك)', 12), ('عميل/فئة سوفتك', 22),
    ('من مطالبة', 14), ('من عميل', 20), ('من فئة', 20), ('فترة المطالبة السابقة', 22),
    ('إلى مطالبة', 14), ('إلى عميل', 20), ('إلى فئة', 20), ('فئة الفوترة', 14), ('موضع الطباعة', 12),
    ('تاريخ الطباعة', 12), ('الملحق', 16),
    ('المحلى قبل الخصم', 12), ('المستورد قبل الخصم', 12), ('الترسية قبل الخصم', 12),
    ('الإجمالى قبل الخصم', 12), ('خصم المحلى', 11), ('خصم المستورد', 11), ('خصم الترسية', 11),
    ('إجمالى الخصم', 12), ('صافى الفاتورة', 12), ('صافى المطالبة السابقة', 12),
    ('نسب الخصم (محلى/مستورد/ترسية)', 20),
    ('سبب الاستبعاد', 26), ('استبعد بواسطة', 16), ('وقت الاستبعاد', 16),
    ('سبب الإضافة', 26), ('أضيف بواسطة', 16), ('وقت الإضافة', 16), ('طريقة الإضافة', 18),
    ('تحذير العميل الأصلي', 30), ('موجودة أيضاً في', 30),
]

EDIT_COLUMNS = [
    ('م', 6), ('النوع', 12), ('رقم الإيصال', 12), ('الفرع', 16), ('كود المستند', 8), ('المطالبة', 14),
    ('قبل ← بعد', 50), ('تفاصيل', 40), ('فرق الصافى', 12), ('الحالة', 11), ('الأثر على مستنداتنا', 14),
    ('العُقد', 12), ('طُبِّق بواسطة', 16), ('وقت التطبيق', 16), ('استرجع بواسطة', 16),
    ('وقت استرجاع سوفتك', 16), ('وقت استرجاع الأثر', 16), ('السبب', 30), ('الخطأ', 30),
]


def _move_values(i, r):
    f, t = r['from'] or {}, r['to'] or {}
    return [
        i, f"#{r['docnumber']}", r['branch'], r['doccode'], r['patient'], r['softech_patient'],
        _iso(r['softech_date']), _iso(r['effective_date']), 'نعم' if r['month_changed'] else '—',
        r['motalba_nos'], r['softech_personcode'], r['softech_ppersoncode'], r['softech_client'],
        f.get('claim_number', ''), f.get('client', ''), f.get('subclient', ''), f.get('period', ''),
        t.get('claim_number', ''), t.get('client', ''), t.get('subclient', ''), r['billing_group'],
        r['placement'], _iso(r['print_date']), r['supplement'],
        *[float(r[k]) for k in MONEY_FIELDS],
        float(r['from_net']) if r['from_net'] is not None else None, r['pcts'],
        r['excluded_reason'], r['excluded_by'], _local(r['excluded_at']),
        r['add_reason'], r['added_by'], _local(r['added_at']), r['add_kind'], r['warning'], r['also_in'],
    ]


def build_reallocation_excel(data) -> HttpResponse:
    import openpyxl
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter

    from apps.finance.recon_labels import branch_label as BL
    from core.export_safety import neutralise_formulas
    from .export import (ALIGN_CENTER, ALIGN_RIGHT, FILL_GRAND, FILL_HEADER, FILL_SUBTOTAL, FONT_GRAND,
                         FONT_HEADER, FONT_SUBTOTAL, _a, _margins, _w)

    money_fmt = '#,##0.00'
    flag_fill = PatternFill('solid', fgColor='FFF2CC')
    period = f"{_iso(data['date_from'])} → {_iso(data['date_to'])}"
    mode_label = 'حسب وقت الإجراء' if data['mode'] == MODE_ACTION else 'حسب فترة المطالبة'
    wb = openpyxl.Workbook()

    def sheet(ws, title, columns):
        ws.sheet_view.rightToLeft = True
        _margins(ws, 'landscape')
        _w(ws, 1, 1, title, font=FONT_GRAND, fill=FILL_GRAND)
        _w(ws, 2, 1, f'الفترة: {period} · {mode_label}')
        for c, (_, width) in enumerate(columns, start=1):
            ws.column_dimensions[get_column_letter(c)].width = width

    def header(ws, row, columns):
        for c, (h, _) in enumerate(columns, start=1):
            _w(ws, row, c, h, font=FONT_HEADER, fill=FILL_HEADER, align=_a('center', 'center', wrap=True))
        ws.row_dimensions[row].height = 30

    # sheet 1 — movements
    ws = wb.active
    ws.title = 'إعادة التوزيع'
    sheet(ws, 'تقرير إعادة توزيع الروشتات بين المطالبات', MOVE_COLUMNS)
    money_cols = range(25, 35)
    r = 4
    for name in ('moved', 'removed', 'added'):
        rows = data[name]
        _w(ws, r, 1, f'{SECTION_TITLES[name]} ({len(rows)})', font=FONT_SUBTOTAL, fill=FILL_SUBTOTAL)
        r += 1
        header(ws, r, MOVE_COLUMNS)
        r += 1
        for i, row in enumerate(rows, start=1):
            vals = _move_values(i, row)
            vals[2] = BL(vals[2])
            for c, v in enumerate(vals, start=1):
                _w(ws, r, c, v, fmt=money_fmt if c in money_cols else None,
                   align=_a('left', 'center') if c in money_cols else ALIGN_RIGHT,
                   fill=flag_fill if (c == 9 and row['month_changed']) else None)
            r += 1
        tot = data['summary']['sections'][name]
        _w(ws, r, 1, 'الإجمالى', font=FONT_SUBTOTAL, fill=FILL_SUBTOTAL)
        for f, c in (('gross_before', 28), ('total_discount', 32), ('net_after', 33)):
            _w(ws, r, c, float(tot[f]), font=FONT_SUBTOTAL, fill=FILL_SUBTOTAL, fmt=money_fmt,
               align=_a('left', 'center'))
        r += 3

    # sheet 2 — SOFTECH edits
    ws = wb.create_sheet('تعديلات سوفتك')
    sheet(ws, 'تعديلات سوفتك (أسعار / تواريخ / بنود)', EDIT_COLUMNS)
    header(ws, 4, EDIT_COLUMNS)
    r = 5
    for i, e in enumerate(data['edits'], start=1):
        vals = [i, e['kind'], f"#{e['docnumber']}", BL(e['branch']), e['doccode'], e['claim_number'],
                e['before_after'], e['details'], float(e['net_delta']) if e['net_delta'] is not None else None,
                e['status'], e['overlay'], e['nodes'], e['applied_by'], _local(e['applied_at']),
                e['reverted_by'], _local(e['reverted_at']), _local(e['overlay_reverted_at']),
                e['reason'], e['error']]
        for c, v in enumerate(vals, start=1):
            _w(ws, r, c, v, fmt=money_fmt if c == 9 else None,
               align=_a('right', 'center', wrap=True) if c in (7, 8) else ALIGN_RIGHT)
        r += 1
    ws.print_title_rows = '4:4'

    # sheet 3 — summary
    ws = wb.create_sheet('ملخص')
    sheet(ws, 'ملخص إعادة التوزيع وتعديلات سوفتك', [('البند', 34), ('العدد', 10), ('الإجمالى قبل الخصم', 16),
                                                   ('إجمالى الخصم', 16), ('صافى الفاتورة', 16)])
    s = data['summary']
    r = 4

    def block(title, items):
        nonlocal r
        _w(ws, r, 1, title, font=FONT_SUBTOTAL, fill=FILL_SUBTOTAL)
        r += 1
        for c, h in enumerate(('البند', 'العدد', 'الإجمالى قبل الخصم', 'إجمالى الخصم', 'صافى الفاتورة'), 1):
            _w(ws, r, c, h, font=FONT_HEADER, fill=FILL_HEADER, align=ALIGN_CENTER)
        r += 1
        for label, t in items:
            _w(ws, r, 1, label)
            _w(ws, r, 2, t['count'], align=ALIGN_CENTER)
            for c, f in enumerate(TOTAL_FIELDS, start=3):
                _w(ws, r, c, float(t[f]), fmt=money_fmt, align=_a('left', 'center'))
            r += 1
        r += 1

    block('حسب القسم', [(SECTION_TITLES[k], v) for k, v in s['sections'].items()] + [('الإجمالى العام', s['grand'])])
    claim_items = []
    for num, t in s['claims'].items():
        if t['from']['count']:
            claim_items.append((f'{num} — خرجت منها', t['from']))
        if t['to']['count']:
            claim_items.append((f'{num} — دخلت إليها', t['to']))
    block('حسب المطالبة', claim_items)
    block('حسب الفرع', [(BL(b), t) for b, t in s['branches'].items()])
    _w(ws, r, 1, 'تعديلات سوفتك', font=FONT_SUBTOTAL, fill=FILL_SUBTOTAL)
    r += 1
    for kind, n in sorted(s['edits'].items()):
        _w(ws, r, 1, kind)
        _w(ws, r, 2, n, align=ALIGN_CENTER)
        r += 1
    _w(ws, r, 1, 'صافى فروق التعديلات')
    _w(ws, r, 5, float(s['edit_net_delta']), fmt=money_fmt, align=_a('left', 'center'))

    buf = io.BytesIO()
    neutralise_formulas(wb).save(buf)
    filename = f"تقرير_إعادة_التوزيع_{_iso(data['date_from'])}_{_iso(data['date_to'])}.xlsx"
    from urllib.parse import quote
    resp = HttpResponse(buf.getvalue(),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = (f'attachment; filename="reallocation_{_iso(data["date_from"])}_'
                                   f'{_iso(data["date_to"])}.xlsx"; filename*=UTF-8\'\'{quote(filename)}')
    return resp

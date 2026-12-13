"""
Owner BI S3a — the plans API (/api/bi/plans/, /api/bi/plan-meta/). Same two locks as the rest of BI
(`BI` from views.py: role + named grant), company-level data (R7 / B-1), nothing here reads SOFTECH.

  GET|POST  plans/                      list (no build, flat queries) / create a draft
  GET|PATCH|DELETE  plans/<id>/         the plan with opening, assumptions, events, is_current, can_approve
  PUT       plans/<id>/assumptions/     upsert one assumption (body = the row)   DELETE .../assumptions/<aid>/
  POST      plans/<id>/events/          PATCH|DELETE plans/<id>/events/<eid>/
  PUT       plans/<id>/opening/<code>/  {amount} set, or null / blank to clear
  POST      plans/<id>/run/             run (or reuse) — 200 {problems, results|null}
  GET       plans/<id>/results/         the shown run (draft: the run for the current inputs, else the newest;
                                        not a draft: the run it was approved with), 404 when none, with is_current
  GET|PUT   plans/<id>/shifts/          the low / high stress shifts (PUT {scenario, values}, draft only)
  GET       plans/<id>/stress/scenarios|sweep|grid/   calculated on request from the shown run's stored inputs
  POST      plans/<id>/revise|approve|lock/
  GET       plan-meta/                  keys, lines, modes, kinds, defaults, live branches — Arabic labels
Errors: body shape → 400 {detail}; PlanError / FigureError / ValidationError → 400 {errors: [...]}.
Amounts go out as strings. Every service call returns the FRESH plan row: serialise that one.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Max, OuterRef, Subquery
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from core.permissions import matrix_allows

from . import access, actuals, plan_assumptions, plan_engine, plan_runs, plan_shifts, plan_stress, plans
from .models import (BiLine, Facility, Plan, PlanAssumption, PlanEvent, PlanOpening, PlanRun)
from .official import FigureError
from .serializers import jsonable
from .views import BI, _bad, _bad_body, _not_found, _object_body

EVENT_REQUIRED = {
    'branch_open': ['mature_sales', 'monthly_cost'],
    'branch_close': ['branch'],
    'capex': ['life_months'],
    'facility_draw': ['fac_kind', 'rate_pct', 'repayment', 'tenor_months (term_loan only)'],
}


def _refused(exc) -> Response:
    msgs = [str(exc)] if isinstance(exc, FigureError) else [str(m) for m in exc.messages]
    return Response({'errors': msgs}, status=status.HTTP_400_BAD_REQUEST)


def _name(staff):
    return staff.full_name if staff is not None else ''


# ── JSON ─────────────────────────────────────────────────────────────────────────────────────────

def plan_json(p, last_run_at=None) -> dict:
    return {'id': p.id, 'name': p.name, 'kind': p.kind, 'kind_label': p.get_kind_display(),
            'base_year': p.base_year, 'base_month': p.base_month, 'horizon_months': p.horizon_months,
            'status': p.status, 'status_label': p.get_status_display(), 'version': p.version,
            'parent': p.parent_id, 'note': p.note,
            'approved_by': _name(p.approved_by) if p.approved_by_id else '', 'approved_at': p.approved_at,
            'last_run_at': last_run_at}


def assumption_json(a) -> dict:
    return {'id': a.id, 'key': a.key, 'line': a.line, 'mode': a.mode, 'year': a.year, 'month': a.month,
            'branch': a.branch_id, 'value': str(a.value), 'note': a.note}


def event_json(e) -> dict:
    row = {'id': e.id, 'branch': e.branch_id}
    for f in plan_assumptions.EVENT_FIELDS:
        if f != 'branch_id':
            row[f] = jsonable(getattr(e, f))
    return row


def _opening_rows(plan) -> list:
    have = {o.line_id: o for o in PlanOpening.objects.filter(plan=plan)}
    out = []
    for ln in BiLine.objects.filter(kind='bs').order_by('order'):
        o = have.get(ln.id)
        out.append({'code': ln.code, 'label_ar': ln.label_ar, 'label_en': ln.label_en, 'side': ln.bs_side,
                    'amount': None if o is None else str(o.amount), 'source': None if o is None else o.source})
    return out


def _get_plan(pk):
    return Plan.objects.select_related('approved_by').filter(pk=pk).first()


def detail_json(plan, profile) -> dict:
    if plan.status == 'draft':
        current, problems = plan_runs.current(plan)       # ONE full build per request (a draft only)
    else:
        current, problems = None, []                      # approved / locked: never changes, nothing to re-run
    last = plan_runs.shown(plan, current)
    out = plan_json(plan, last.ran_at if last else None)
    out['opening'] = _opening_rows(plan)
    out['opening_status'] = jsonable(plan_assumptions.opening_status(plan))
    out['assumptions'] = [assumption_json(a) for a in plan.assumptions.order_by('key', 'line', 'year', 'month',
                                                                                'branch_id')]
    out['events'] = [event_json(e) for e in plan.events.all()]
    out['problems'] = problems
    out['is_current'] = plan_runs.is_current(plan, last, current)
    out['can_approve'] = (plan.status == 'draft' and access.can_manage_grants(profile)
                          and PlanRun.objects.filter(plan=plan, inputs_hash=current,
                                                     engine_version=plan_engine.ENGINE_VERSION).exists())
    return out


# ── plans ────────────────────────────────────────────────────────────────────────────────────────

@api_view(['GET', 'POST'])
@permission_classes(BI)
def plan_list(request):
    if request.method == 'GET':
        pinned = PlanRun.objects.filter(pk=OuterRef('approved_run_id')).values('ran_at')[:1]
        rows = (Plan.objects.select_related('approved_by')
                .annotate(last_run=Max('runs__ran_at'), pinned_run_at=Subquery(pinned)).order_by('-id'))
        # a non-draft plan never changes: its last run is the one it was approved with
        return Response({'rows': [plan_json(p, p.last_run if p.status == 'draft' else p.pinned_run_at)
                                  for p in rows]})
    data = _object_body(request)
    if data is None:
        return _bad_body()
    try:
        plan = plans.create({k: data[k] for k in plans.PLAN_FIELDS if k in data}, by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(plan_json(plan), status=status.HTTP_201_CREATED)


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes(BI)
def plan_detail(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    profile = request.user.staff_profile
    if request.method == 'GET':
        return Response(detail_json(plan, profile))
    try:
        if request.method == 'DELETE':
            plans.delete(plan, by=profile)
            return Response(status=status.HTTP_204_NO_CONTENT)
        data = _object_body(request)
        if data is None:
            return _bad_body()
        fresh = plans.update(plan, {k: data[k] for k in plans.PLAN_FIELDS if k in data}, by=profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(plan_json(fresh))


@api_view(['PUT'])
@permission_classes(BI)
def plan_assumption(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    data = _object_body(request)
    if data is None:
        return _bad_body()
    try:
        row = plan_assumptions.set_assumption(plan, data, by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(assumption_json(row))


@api_view(['DELETE'])
@permission_classes(BI)
def plan_assumption_delete(request, pk, aid):
    row = PlanAssumption.objects.select_related('plan').filter(pk=aid, plan_id=pk).first()
    if row is None:
        return _not_found()
    try:
        plan_assumptions.delete_assumption(row, by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@permission_classes(BI)
def plan_events(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    data = _object_body(request)
    if data is None:
        return _bad_body()
    try:
        ev = plan_assumptions.save_event(plan, data, by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(event_json(ev), status=status.HTTP_201_CREATED)


@api_view(['PATCH', 'DELETE'])
@permission_classes(BI)
def plan_event(request, pk, eid):
    ev = PlanEvent.objects.select_related('plan').filter(pk=eid, plan_id=pk).first()
    if ev is None:
        return _not_found()
    profile = request.user.staff_profile
    try:
        if request.method == 'DELETE':
            plan_assumptions.delete_event(ev, by=profile)
            return Response(status=status.HTTP_204_NO_CONTENT)
        data = _object_body(request)
        if data is None:
            return _bad_body()
        ev = plan_assumptions.save_event(ev.plan, data, by=profile, pk=ev.pk)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(event_json(ev))


@api_view(['PUT'])
@permission_classes(BI)
def plan_opening(request, pk, line_code):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    data = _object_body(request)
    if data is None:
        return _bad_body()
    if 'amount' not in data:
        return _bad('المبلغ مطلوب (أو null لمسح البند) — amount is required (null clears the line)')
    try:
        row = plan_assumptions.set_opening(plan, line_code, data['amount'], by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response({'code': line_code, 'amount': None if row is None else str(row.amount),
                     'source': None if row is None else row.source})


# ── runs and lifecycle ───────────────────────────────────────────────────────────────────────────

@api_view(['POST'])
@permission_classes(BI)
def plan_run(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    return Response(plan_runs.run_plan(plan, by=request.user.staff_profile))


@api_view(['GET'])
@permission_classes(BI)
def plan_results(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    digest = plan_runs.current_hash(plan) if plan.status == 'draft' else None     # one build per request
    run = plan_runs.shown(plan, digest)
    if run is None:
        return Response({'detail': 'لا يوجد تشغيل لهذه الخطة — No run yet'}, status=status.HTTP_404_NOT_FOUND)
    return Response({'run_id': run.id, 'inputs_hash': run.inputs_hash, 'engine_version': run.engine_version,
                     'ran_at': run.ran_at, 'ran_by': _name(run.ran_by) if run.ran_by_id else '',
                     'is_current': plan_runs.is_current(plan, run, digest), 'results': run.results})


def _shifts_json(plan, profile) -> dict:
    return {**plan_shifts.get(plan), 'keys': plan_shifts.KEY_META,
            'editable': plan.status == 'draft' and matrix_allows(profile, 'bi', 'edit')}


@api_view(['GET', 'PUT'])
@permission_classes(BI)
def plan_shift_sets(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    profile = request.user.staff_profile
    if request.method == 'PUT':
        data = _object_body(request)
        if data is None:
            return _bad_body()
        try:
            plan_shifts.set(plan, data.get('scenario'), data.get('values'), by=profile)
        except (FigureError, DjangoValidationError) as exc:
            return _bad(str(exc) if isinstance(exc, FigureError) else exc.messages[0])
        plan = _get_plan(pk)
    return Response(_shifts_json(plan, profile))


def _stress(request, pk, compute):
    """Run `compute(plan, inputs)` on the stored inputs of the run on screen; nothing is stored."""
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    digest = plan_runs.current_hash(plan) if plan.status == 'draft' else None
    run = plan_runs.shown(plan, digest)
    if run is None:
        return Response({'detail': 'شغّل الخطة أولًا'}, status=status.HTTP_409_CONFLICT)
    inputs = PlanRun.objects.values_list('inputs', flat=True).get(pk=run.pk)
    try:
        out = compute(plan, inputs)
    except plan_stress.StressError as exc:
        return _bad(str(exc))
    return Response({'run_id': run.id, 'is_current': plan_runs.is_current(plan, run, digest), **out})


@api_view(['GET'])
@permission_classes(BI)
def plan_stress_scenarios(request, pk):
    def compute(plan, inputs):
        rows = plan_stress.scenarios(inputs, plan_shifts.get(plan))
        base = next(r for r in rows if r['scenario'] == 'base')
        locked = base['metrics']['closing_cash'] is None          # cash flow locked: only net profit is offered
        return {'metrics_available': ['net_profit'] if locked else list(plan_stress.METRICS), 'rows': rows}
    return _stress(request, pk, compute)


@api_view(['GET'])
@permission_classes(BI)
def plan_stress_sweep(request, pk):
    metric = request.query_params.get('metric') or 'net_profit'
    return _stress(request, pk, lambda plan, inputs: plan_stress.sweep(inputs, metric))


@api_view(['GET'])
@permission_classes(BI)
def plan_stress_grid(request, pk):
    q = request.query_params
    return _stress(request, pk, lambda plan, inputs: plan_stress.grid(
        inputs, q.get('x'), q.get('y'), q.get('metric') or 'net_profit'))


@api_view(['POST'])
@permission_classes(BI)
def plan_revise(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    try:
        new = plans.revise(plan, by=request.user.staff_profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(plan_json(new), status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes(BI)
def plan_approve(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny_owner('اعتماد الخطة للمالك فقط')
    try:
        fresh = plans.approve(plan, by=profile, inputs_hash=plan_runs.current_hash)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(plan_json(fresh))


@api_view(['POST'])
@permission_classes(BI)
def plan_lock(request, pk):
    plan = _get_plan(pk)
    if plan is None:
        return _not_found()
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny_owner('قفل الخطة للمالك فقط')
    try:
        fresh = plans.lock(plan, by=profile)
    except (FigureError, DjangoValidationError) as exc:
        return _refused(exc)
    return Response(plan_json(fresh))


def _deny_owner(text):
    return Response({'detail': text}, status=status.HTTP_403_FORBIDDEN)


# ── meta ─────────────────────────────────────────────────────────────────────────────────────────

def _choices(pairs, skip_blank=True):
    return [{'value': v, 'label': label} for v, label in pairs if not (skip_blank and v == '')]


@api_view(['GET'])
@permission_classes(BI)
def plan_meta(request):
    """Everything the plan screen needs to draw its forms, so the screen holds no rule of its own."""
    today = timezone.localdate()
    pa = plan_assumptions
    labels = dict(PlanAssumption.KEY_CHOICES)
    lines = {ln.code: ln for ln in BiLine.objects.filter(code__in=pa.LINE_CODES)}
    return Response({
        'keys': [{'key': k, 'label': labels[k], 'branch': k in pa.BRANCH_KEYS,
                  'unit': 'pct' if k in pa.PCT_KEYS else 'days' if k in pa.DAYS_KEYS else 'line',
                  'default': None if k not in pa.DEFAULTS else str(pa.DEFAULTS[k])} for k in pa.KEYS],
        'line_codes': [{'code': c, 'label_ar': lines[c].label_ar, 'label_en': lines[c].label_en}
                       for c in pa.LINE_CODES if c in lines],
        'modes': [{'value': m, 'label': dict(PlanAssumption.MODE_CHOICES)[m]} for m in pa.LINE_MODES],
        'event_kinds': _choices(PlanEvent.KIND_CHOICES),
        'event_required': EVENT_REQUIRED,
        'facility_kinds': _choices(Facility.KIND_CHOICES),
        'repayments': _choices(Facility.REPAYMENT_CHOICES),
        'plan_kinds': _choices(Plan.KIND_CHOICES),
        'statuses': _choices(Plan.STATUS_CHOICES),
        'opening_lines': [{'code': ln.code, 'label_ar': ln.label_ar, 'label_en': ln.label_en,
                           'side': ln.bs_side} for ln in BiLine.objects.filter(kind='bs').order_by('order')],
        'defaults': {k: str(v) for k, v in pa.DEFAULTS.items()},
        'max_horizon': 72,
        'branches': [{'id': b.pk, 'name': b.name} for b in actuals.live_branches(today.year, today.month)],
    })

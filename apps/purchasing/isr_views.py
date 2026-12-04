"""
apps/purchasing/isr_views.py — /supply workspace: ISR (طلب توريد) generation API.

proposed → approved (human review) → pushed (written to SOFTECH, stockisrm israpp=1
+ stockisr). Gated behind settings.ISR_WRITER_ENABLED (enforced in push_isr_record).

  GET  isr/pushes/           — recent ISR proposals (summary)
  GET  isr/pushes/<pk>/      — one proposal + its line snapshot
  POST isr/propose/         — build an ISR proposal for a branch (PG only, no SOFTECH)
  POST isr/pushes/<pk>/approve/  — reviewer signs off
  POST isr/pushes/<pk>/push/      — write the approved ISR to SOFTECH (gated, israpp=1)
"""
import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

from apps.purchasing.access import PURCHASING
from rest_framework.response import Response
from rest_framework import status as http
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.purchasing.models import IsrPush
from apps.branches.models import Branch
from . import isr_writer
from core.export_safety import neutralise_formulas

logger = logging.getLogger(__name__)


def _staff(request):
    return getattr(request.user, 'staff_profile', None) or getattr(request.user, 'staffprofile', None)


def _can_write(request):
    """Roles above OR the SOFTECH groups in settings.SUPPLY_ERP_GROUPS (access.py)."""
    from apps.purchasing.access import can_supply_write
    return can_supply_write(request.user)


def _user_label(user, names):
    """Our usernames are SOFTECH user codes → '1509 · BASSEM' (code + SOFTECH userid)."""
    from apps.purchasing.isr_fulfillment import user_label
    return user_label(user.username, names) if user else None


def _summary(p, names=None):
    if names is None:
        from apps.purchasing.isr_fulfillment import user_names
        names = user_names(u.username for u in (p.created_by, p.approved_by) if u)
    return {
        'id': p.id, 'status': p.status, 'status_label': p.get_status_display(),
        'branchcode': p.branchcode, 'branch_name': (p.branch.name if p.branch_id else ''),
        'dest_branchcode': p.dest_branchcode, 'kind': p.kind, 'kind_label': p.get_kind_display(),
        'linked_push_id': p.linked_push_id,
        'run_id': p.run_id, 'isrdocnumber': p.isrdocnumber,
        'coverage_months': p.coverage_months,
        'line_count': p.line_count, 'docvalue': float(p.docvalue),
        'created_by': _user_label(p.created_by, names), 'created_at': p.created_at,
        'approved_by': _user_label(p.approved_by, names), 'approved_at': p.approved_at,
        'pushed_at': p.pushed_at, 'error': p.error,
        'origin_isr': p.origin_isr, 'notes': p.notes,
        'origin_request_id': p.origin_request_id, 'origin_donor': p.origin_donor,
        'params': p.params or {}, 'route_tag': p.route_tag,
        'waits': _waits(p),
    }


def _waits(p):
    """A forwarding leg still to push (any planner): is its branch → HQ leg received at HQ yet?"""
    from apps.purchasing import isr_guards
    if (p.kind != IsrPush.KIND_HQ_TO_BRANCH or p.status not in ('proposed', 'approved')
            or not p.linked_push_id):
        return None
    feeder = p.linked_push
    if feeder.kind != IsrPush.KIND_BRANCH_TO_HQ:
        return None
    st = isr_guards.receipt_status(feeder)
    return {'feeder_id': feeder.pk, 'feeder_branch': feeder.branchcode, 'feeder_status': feeder.status,
            'received': st['received'], 'why': st['why'], 'stale': st['stale'],
            'waiting_days': st['waiting_days']}


def _detail(p):
    d = _summary(p)
    d['stat_labels'] = _stat_labels()
    d['lines'] = p.lines_snapshot or []
    return d


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_list(request):
    from apps.purchasing.isr_fulfillment import user_names
    qs = list(IsrPush.objects.select_related('branch', 'created_by', 'approved_by').all()[:100])
    names = user_names(u.username for p in qs for u in (p.created_by, p.approved_by) if u)
    return Response({'results': [_summary(p, names) for p in qs],
                     'writer_enabled': isr_writer.writer_enabled(),
                     'can_write': _can_write(request)})


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_detail(request, pk):
    return Response(_detail(get_object_or_404(IsrPush, pk=pk)))


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_propose(request):
    """Build an ISR proposal for a branch (READ-ONLY vs SOFTECH — engine gaps + item
    master). Persists an IsrPush(proposed) with the reviewed line snapshot."""
    branchcode = str(request.data.get('branch') or '').strip()
    if not branchcode:
        return Response({'detail': 'حدد الفرع.'}, status=http.HTTP_400_BAD_REQUEST)
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بإنشاء طلبات التوريد.'}, status=http.HTTP_403_FORBIDDEN)
    max_lines = request.data.get('max_lines') or None
    from_hq = bool(request.data.get('from_hq'))   # HQ→branch vs branch self-request
    # owner 2026-10-24: SOFTECH's rule by default; 'engine' = the old engine-gap rule
    rule = 'engine' if request.data.get('rule') == 'engine' else 'softech'
    cov = request.data.get('coverage_months')
    try:
        cov = float(cov) if cov not in (None, '', 0, '0') else None
    except (TypeError, ValueError):
        cov = None
    try:
        p, plan = isr_writer.create_proposal(branchcode, created_by=request.user, from_hq=from_hq,
                                             max_lines=(int(max_lines) if max_lines else None),
                                             coverage_months=cov, rule=rule, rule_data=request.data,
                                             return_plan=True)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    except Exception:                              # server 100 unreachable etc. — details to the log only
        logger.exception('isr propose failed for %s', branchcode)
        return Response({'detail': 'تعذّر قراءة SOFTECH (سيرفر 100) — حاول مرة أخرى بعد قليل.'},
                        status=http.HTTP_503_SERVICE_UNAVAILABLE)
    if p is None:
        if rule == 'softech':
            return Response({'detail': 'لا توجد أصناف مطلوبة بهذه الإعدادات.', 'stats': plan.get('stats'),
                             'stat_labels': _stat_labels()}, status=http.HTTP_400_BAD_REQUEST)
        return Response({'detail': 'لا توجد أصناف ناقصة (gap>0) لهذا الفرع في آخر تشغيل.'},
                        status=http.HTTP_400_BAD_REQUEST)
    return Response(_detail(p), status=http.HTTP_201_CREATED)


def _stat_labels():
    from apps.purchasing.isr_softech import STAT_LABELS
    return STAT_LABELS


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_filter_options(request):
    """Choices for the SOFTECH-style filters on «طلب توريد جديد» (catalog, PG only)."""
    from django.core.cache import cache
    from apps.purchasing import isr_softech
    data = cache.get('isr_filter_options')
    if data is None:
        data = isr_softech.filter_options()
        cache.set('isr_filter_options', data, 60 * 30)
    return Response({**data, 'stat_labels': isr_softech.STAT_LABELS, 'defaults': isr_softech.screen_defaults(),
                     'min_pack_fraction': isr_softech.MIN_PACK_FRACTION})


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_transfer_preview(request):
    """Available (surplus A → deficit B) pairs from the latest transfer-recommendation
    run — for the /supply inter-branch picker. READ-ONLY."""
    from collections import defaultdict
    from apps.purchasing.models import TransferRecommendationRun, TransferRecommendation
    run = (TransferRecommendationRun.objects.filter(status='success').order_by('-id').first())
    if run is None:
        return Response({'run_id': None, 'pairs': []})
    agg = defaultdict(lambda: {'items': 0, 'qty': 0.0, 'value': 0.0})
    for r in (TransferRecommendation.objects.filter(run=run)
              .select_related('from_branch', 'to_branch')
              .only('quantity', 'estimated_value',
                    'from_branch__softech_branch_id', 'from_branch__name',
                    'to_branch__softech_branch_id', 'to_branch__name')):
        if not (r.from_branch_id and r.to_branch_id):
            continue
        k = (r.from_branch.softech_branch_id, r.from_branch.name,
             r.to_branch.softech_branch_id, r.to_branch.name)
        a = agg[k]
        a['items'] += 1
        a['qty'] += float(r.quantity or 0)
        a['value'] += float(r.estimated_value or 0)
    pairs = [{'from': k[0], 'from_name': k[1], 'to': k[2], 'to_name': k[3],
              'items': v['items'], 'qty': round(v['qty'], 1), 'value': round(v['value'], 0)}
             for k, v in agg.items()]
    pairs.sort(key=lambda p: -p['value'])
    return Response({'run_id': run.id, 'pairs': pairs})


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_transfer_export(request):
    """Excel of the inter-branch recommendations — one pair (?from=&to=) or all. READ-ONLY."""
    from django.http import HttpResponse
    from apps.purchasing.supply_exports import transfer_pairs_excel
    a, b = request.query_params.get('from') or None, request.query_params.get('to') or None
    resp = HttpResponse(transfer_pairs_excel(from_code=a, to_code=b),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    name = f'transfer_{a}_to_{b}' if a and b else 'transfers_all'
    resp['Content-Disposition'] = f'attachment; filename="{name}_{timezone.localdate():%Y-%m-%d}.xlsx"'
    return resp


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_transfer(request):
    """Create the two linked ISR proposals (A→HQ, HQ→B) for one or all deficit↔surplus
    pairs from the latest transfer-recommendation run."""
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بتوليد التوزيعات.'}, status=http.HTTP_403_FORBIDDEN)
    skipped = []
    try:
        created = isr_writer.generate_transfers_from_run(
            from_branch=(request.data.get('from') or None),
            to_branch=(request.data.get('to') or None),
            max_pairs=(int(request.data['max_pairs']) if request.data.get('max_pairs') else None),
            created_by=request.user, skipped=skipped)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    return Response({'created': created, 'count': len(created), 'skipped': skipped},
                    status=http.HTTP_201_CREATED)


def _categories(params):
    """category=a,b · category=a&category=b · category[]=a (axios array style) → ['a','b'] | None."""
    raw = params.getlist('category') + params.getlist('category[]')
    cats = [c.strip() for v in raw for c in str(v).split(',') if c.strip()]
    return cats or None


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def distribution_preview(request):
    """L3 توزيعة suggestions from the latest run: summary + sample. READ-ONLY."""
    from apps.purchasing import distribution
    cats = _categories(request.query_params)
    try:
        limit = int(request.query_params.get('limit', 300))
    except (TypeError, ValueError):
        limit = 300
    try:
        # ONE analysis: the counts per category and the filtered list come from the same
        # suggestions (it used to analyse twice — slow, and the list could disagree)
        every = distribution.analyze()
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    summ = distribution.summarize(every)
    sugs = [x for x in every if not cats or x['category'] in cats]
    from apps.purchasing.rate_writer import _latest_run
    run = _latest_run()
    if request.query_params.get('format') == 'xlsx':
        # the screen's filters (categories + search) → the same rows in Excel, all of them
        from django.http import HttpResponse
        from apps.catalog.wildcard import text_matches
        from apps.purchasing.supply_exports import CAT_LABELS, distribution_excel
        q = request.query_params.get('q', '').strip()
        rows = [x for x in sugs if not q or text_matches(f"{x['itemcode']} {x['item_name']}", q)]
        flt = {'الفئات': '، '.join(CAT_LABELS.get(c, c) for c in cats) if cats else 'الكل', 'بحث': q}
        resp = HttpResponse(distribution_excel(rows, filters=flt, run=run),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="distribution_{timezone.localdate():%Y-%m-%d}.xlsx"'
        return resp
    return Response({'summary': summ, 'suggestions': sugs[:limit], 'filtered_total': len(sugs),
                     'can_write': _can_write(request),
                     # where the stock / rate next to each move come from (shown on screen)
                     'positions_source': {'run_id': run.pk if run else None,
                                          'run_at': (run.finished_at or run.started_at) if run else None}})


# ── «التوزيعة» plan (doc 30 phases B–D). Company-level purchasing data: HQ plans moves between
#    all branches, so it is not branch-scoped; reading needs the purchasing module, building and
#    generating need can_supply_write. Building reads SOFTECH only; generating writes PG drafts only.
_MOVE_FIELDS = ('id', 'itemcode', 'item_name', 'from_code', 'to_code', 'qty', 'unit_cost', 'value', 'wave',
                'rank', 'category', 'reasons', 'status', 'status_note', 'conflicts', 'position',
                'isr_push_id', 'feeder_push_id')


def _plan_payload(plan, request, with_moves=True):
    from apps.purchasing.distribution_plan import WAVE_LABELS
    from apps.purchasing.isr_fulfillment import user_names
    names = user_names(u.username for u in (plan.created_by, plan.generated_by) if u)
    out = {'id': plan.id, 'status': plan.status, 'status_label': plan.get_status_display(),
           'created_at': plan.created_at, 'created_by': _user_label(plan.created_by, names),
           'generated_at': plan.generated_at, 'generated_by': _user_label(plan.generated_by, names),
           'run_id': plan.run_id, 'inputs': plan.inputs, 'totals': plan.totals, 'documents': plan.documents,
           'wave_labels': WAVE_LABELS, 'can_write': _can_write(request),
           'status_labels': dict(plan.moves.model.STATUS_CHOICES)}
    if with_moves:
        moves = []
        for m in plan.moves.all().values(*_MOVE_FIELDS):
            m['unit_cost'], m['value'] = float(m['unit_cost']), float(m['value'])
            moves.append(m)
        out['moves'] = moves
    return out


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def distribution_plan(request):
    """The latest plan (or ?id=) with its moves. READ-ONLY."""
    from apps.purchasing.models import DistributionPlan
    pid = request.query_params.get('id')
    plan = (get_object_or_404(DistributionPlan, pk=pid) if pid
            else DistributionPlan.objects.order_by('-created_at').first())
    if plan is None:
        return Response({'plan': None, 'can_write': _can_write(request)})
    return Response({'plan': _plan_payload(plan, request), 'can_write': _can_write(request)})


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def distribution_plan_build(request):
    """Compute a new plan (reads SOFTECH, writes only our ledger)."""
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك ببناء خطة التوزيعة.'}, status=http.HTTP_403_FORBIDDEN)
    from apps.purchasing import distribution_plan as DP
    cats = request.data.get('categories') or None
    try:
        plan = DP.build(user=request.user, categories=cats)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    except Exception:
        logger.exception('distribution plan build failed')
        return Response({'detail': 'تعذّر بناء الخطة (قراءة سوفتك) — حاول مرة أخرى بعد قليل.'},
                        status=http.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({'plan': _plan_payload(plan, request)}, status=http.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def distribution_plan_generate(request, pk):
    """Proposed ISR drafts from the latest built plan (PG only — SOFTECH is written later by
    approve → push, behind every guard)."""
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بتوليد التوزيعة.'}, status=http.HTTP_403_FORBIDDEN)
    from apps.purchasing import distribution_plan as DP
    from apps.purchasing.models import DistributionPlan
    plan = get_object_or_404(DistributionPlan, pk=pk)
    try:
        res = DP.generate(plan, user=request.user)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    plan.refresh_from_db()
    return Response({**res, 'count': len(res['created']), 'plan': _plan_payload(plan, request)},
                    status=http.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def distribution_plan_export(request, pk):
    """The plan as Excel: waves, conflicts, documents. READ-ONLY."""
    from django.http import HttpResponse
    from apps.purchasing.models import DistributionPlan
    from apps.purchasing.supply_exports import distribution_plan_excel
    plan = get_object_or_404(DistributionPlan, pk=pk)
    resp = HttpResponse(distribution_plan_excel(plan),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="distribution_plan_{plan.pk}.xlsx"'
    return resp


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_approve(request, pk):
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك باعتماد طلبات التوريد.'}, status=http.HTTP_403_FORBIDDEN)
    p = get_object_or_404(IsrPush, pk=pk)
    if p.status != IsrPush.STATUS_PROPOSED:
        return Response({'detail': f'لا يمكن اعتماد طلب حالته {p.get_status_display()}.'},
                        status=http.HTTP_400_BAD_REQUEST)
    from core import maker_checker
    if (refused := maker_checker.refusal(p.created_by, request.user)):    # UAT W5b P0: maker != checker
        return Response({'detail': refused, 'code': 'self_approval'}, status=http.HTTP_403_FORBIDDEN)
    from apps.purchasing.isr_guards import duplicate_pushed
    dup = duplicate_pushed(p)
    p.status = IsrPush.STATUS_APPROVED
    p.approved_by = request.user
    p.approved_at = timezone.now()
    p.notes = request.data.get('notes', p.notes)
    p.save(update_fields=['status', 'approved_by', 'approved_at', 'notes'])
    out = _summary(p)
    if dup is not None:                       # warn at sign-off; the push itself refuses it
        out['warning'] = (f'تنبيه: نفس الأصناف والكميات رُحِّلت لنفس المسار بالطلب #{dup.pk} '
                          f'(ISR {dup.isrdocnumber}) — الترحيل سيُرفض إلا بسبب مكتوب.')
    return Response(out)


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_push(request, pk):
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بالترحيل إلى SOFTECH.'}, status=http.HTTP_403_FORBIDDEN)
    from apps.purchasing.isr_guards import GuardError
    p = get_object_or_404(IsrPush, pk=pk)
    try:
        isr_writer.push_isr_record(p, executed_by=request.user,
                                   force_reason=str(request.data.get('force_reason') or ''),
                                   confirm_count=request.data.get('confirm_count'),
                                   push_reason=str(request.data.get('push_reason') or ''))
    except isr_writer.WriterDisabled as exc:
        return Response({'detail': str(exc), 'gated': True}, status=http.HTTP_409_CONFLICT)
    except GuardError as exc:                 # duplicate / feeder-first — nothing was written
        return Response({'detail': str(exc), 'code': exc.code, 'other': exc.other},
                        status=http.HTTP_409_CONFLICT)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)
    return Response(_detail(p))


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_push_review(request, pk):
    """READ-ONLY: what «ترحيل إلى SOFTECH» would write and its checks against SOFTECH now."""
    from apps.branches.models import Branch
    from apps.purchasing import isr_guards
    from config.sybase import get_branch_connection
    p = get_object_or_404(IsrPush, pk=pk)
    branch = Branch.objects.filter(softech_branch_id=p.branchcode).first()
    if branch is None:
        return Response({'detail': f'الفرع {p.branchcode} غير معرّف'}, status=http.HTTP_400_BAD_REQUEST)
    conn = None
    try:
        conn = get_branch_connection(branch.effective_db_host, branch.effective_db_port,
                                     branch.db_name or 'SOFTECHDB9', interactive=True)
        return Response(isr_guards.review_push(p, conn))
    except Exception as exc:
        from core.errors import public_error
        return Response({'detail': f'تعذّر الاتصال بسوفتك: {public_error(request, exc)}'},
                        status=http.HTTP_502_BAD_GATEWAY)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_cancel(request, pk):
    """Cancel an unpushed draft — reason required, audited (isr_guards.cancel)."""
    from apps.purchasing.isr_guards import GuardError, cancel
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بإلغاء طلبات التوريد.'}, status=http.HTTP_403_FORBIDDEN)
    p = get_object_or_404(IsrPush, pk=pk)
    try:
        cancel(p, user=request.user, reason=str(request.data.get('reason') or ''))
    except GuardError as exc:
        return Response({'detail': str(exc), 'code': exc.code}, status=http.HTTP_400_BAD_REQUEST)
    return Response(_detail(p))


# ── تلبية طلبات الفروع — ISR fulfilment plan (READ-ONLY, isr_fulfillment.py) ────────
FULFIL_CACHE_SECONDS = 60 * 60


def _can_view_fulfilment(request):
    from apps.purchasing.access import can_run_engine, can_supply_write
    return can_supply_write(request.user) or can_run_engine(request.user)


def _fulfil_inputs(request):
    """(isr_numbers, plan settings {months, fill, basis}) from the body — ValueError on bad input."""
    from apps.purchasing import isr_fulfillment as F
    numbers = F.parse_isr_numbers(request.data.get('isrs'))
    return numbers, F.plan_settings(request.data)


def _fulfil_snapshot(request, numbers):
    """Reuse the snapshot the screen already read (token) when it covers the same ISRs —
    re-planning at a new coverage then needs no SOFTECH round trip — else read fresh."""
    import uuid
    from django.core.cache import cache
    from apps.purchasing import isr_fulfillment as F
    token = str(request.data.get('token') or '')
    if token and not request.data.get('refresh'):
        snap = cache.get(f'isr_fulfil:{token}')
        if snap and snap.get('isr_numbers') == numbers:
            return token, snap
    snap = F.collect(numbers)
    token = uuid.uuid4().hex
    cache.set(f'isr_fulfil:{token}', snap, FULFIL_CACHE_SECONDS)
    logger.info('isr fulfilment read by %s: %s', request.user, ','.join(numbers))
    return token, snap


def _fulfil_error(exc):
    from apps.purchasing import isr_fulfillment as F
    if isinstance(exc, F.IsrNotFound):
        return Response({'detail': str(exc), 'missing': exc.missing}, status=http.HTTP_404_NOT_FOUND)
    return Response({'detail': str(exc)}, status=http.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_fulfilment(request):
    """Body {isrs: '261609, 2615043' | [..], coverage: 1.5, token?, refresh?} → the plan."""
    from apps.purchasing import isr_fulfillment as F
    if not _can_view_fulfilment(request):
        return Response({'detail': 'غير مصرح لك.'}, status=http.HTTP_403_FORBIDDEN)
    try:
        numbers, cov = _fulfil_inputs(request)
        token, snap = _fulfil_snapshot(request, numbers)
    except ValueError as exc:
        return _fulfil_error(exc)
    plan = F.compute(snap, **cov)
    plan['token'] = token
    plan['returns'] = F.returns_for(numbers)
    plan['can_write'] = _can_write(request)
    return Response(plan)


@api_view(['GET'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_fulfilment_recent(request):
    """Picker: ISRs raised by branches in the last ?days= (default 14, max 90)."""
    from apps.purchasing import isr_fulfillment as F
    if not _can_view_fulfilment(request):
        return Response({'detail': 'غير مصرح لك.'}, status=http.HTTP_403_FORBIDDEN)
    try:
        days = int(request.query_params.get('days') or 14)
    except (TypeError, ValueError):
        return Response({'detail': 'عدد الأيام غير صالح.'}, status=http.HTTP_400_BAD_REQUEST)
    try:
        rows = F.recent_branch_isrs(days)
    except Exception as exc:          # server 100 unreachable — screen falls back to typing
        logger.warning('isr fulfilment recent list failed: %s', exc)
        return Response({'detail': 'تعذّر الاتصال بسيرفر الرئيسي لقراءة الطلبات.'},
                        status=http.HTTP_503_SERVICE_UNAVAILABLE)
    return Response({'days': max(1, min(days, F.RECENT_MAX_DAYS)), 'results': rows})


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_fulfilment_proposals(request):
    """Body {isrs, coverage, isr?} → donor→HQ return proposals (PROPOSED, PG only) for the
    plan's «from branches» quantities. Always re-reads live stock first, so a proposal is
    never built from a stale screen. SOFTECH is written later by approve → push."""
    from apps.purchasing import isr_fulfillment as F
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بإنشاء مقترحات التحويل.'}, status=http.HTTP_403_FORBIDDEN)
    try:
        numbers, cov = _fulfil_inputs(request)
    except ValueError as exc:
        return _fulfil_error(exc)
    only = str(request.data.get('isr') or '').strip() or None
    if only and only not in numbers:
        return Response({'detail': 'الطلب المحدد ليس ضمن الطلبات المعروضة.'}, status=http.HTTP_400_BAD_REQUEST)
    try:
        snap = F.collect(numbers)                       # fresh read — never a cached snapshot
    except ValueError as exc:
        return _fulfil_error(exc)
    import uuid
    from django.core.cache import cache
    token = uuid.uuid4().hex
    cache.set(f'isr_fulfil:{token}', snap, FULFIL_CACHE_SECONDS)
    result = F.create_donor_returns(snap, cov['months'], only_isr=only, created_by=request.user,
                                    fill=cov['fill'], basis=cov['basis'])
    logger.info('isr fulfilment returns by %s for %s: created=%s skipped=%s', request.user,
                only or ','.join(numbers), [c['id'] for c in result['created']], result['skipped'])
    plan = F.compute(snap, **cov)
    plan.update(token=token, returns=F.returns_for(numbers), can_write=True)
    return Response({**result, 'plan': plan},
                    status=http.HTTP_201_CREATED if result['created'] else http.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_fulfilment_needy(request):
    """Body {isrs, coverage, fill?, basis?} → proposals for the NEEDY branches of the network plan (short of an
    item they did not request): PROPOSED HQ→branch ISRs + DRAFT donor→branch transfers, PG only. Always
    re-reads live stock first. SOFTECH is written later by the usual approve → push / prepare → approve."""
    from apps.purchasing import isr_fulfillment as F
    from apps.purchasing.needy_proposals import PendingIsrUnavailable, create_needy_proposals, skip_counts
    if not _can_write(request):
        return Response({'detail': 'غير مصرح لك بإنشاء مقترحات التحويل.'}, status=http.HTTP_403_FORBIDDEN)
    try:
        numbers, cov = _fulfil_inputs(request)
    except ValueError as exc:
        return _fulfil_error(exc)
    try:
        snap = F.collect(numbers)                       # fresh read — never a cached snapshot
    except ValueError as exc:
        return _fulfil_error(exc)
    import uuid
    from django.core.cache import cache
    token = uuid.uuid4().hex
    cache.set(f'isr_fulfil:{token}', snap, FULFIL_CACHE_SECONDS)
    ref = 'ISR ' + ','.join(numbers)
    try:
        result = create_needy_proposals(snap, cov['months'], fill=cov['fill'], basis=cov['basis'],
                                        source_ref=ref, source_label=ref, created_by=request.user)
    except PendingIsrUnavailable:
        return Response({'detail': 'تعذّر قراءة طلبات الفروع المفتوحة من سيرفر الرئيسي — أعد المحاولة.'},
                        status=http.HTTP_503_SERVICE_UNAVAILABLE)
    logger.info('isr needy proposals by %s for %s: isr=%s transfers=%s skipped=%s', request.user, ref,
                [c['id'] for c in result['isr']], [c['id'] for c in result['transfers']],
                skip_counts(result['skipped']))
    plan = F.compute(snap, **cov)
    plan.update(token=token, returns=F.returns_for(numbers), can_write=True)
    return Response({**result, 'plan': plan},
                    status=http.HTTP_201_CREATED if result['isr'] or result['transfers'] else http.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated, PURCHASING])
def isr_fulfilment_export(request):
    """Same body → the formula-driven Excel workbook (same snapshot as the screen). The screen
    starts it as a background job instead (export/jobs/, performance Stage 4); both run
    isr_fulfilment_export_response."""
    if not _can_view_fulfilment(request):
        return Response({'detail': 'غير مصرح لك.'}, status=http.HTTP_403_FORBIDDEN)
    return isr_fulfilment_export_response(request)


def isr_fulfilment_export_response(request):
    """The workbook as an HttpResponse. `request` only needs data and user (the job replays it)."""
    import io
    from django.http import HttpResponse
    from apps.purchasing import isr_fulfillment as F
    try:
        numbers, cov = _fulfil_inputs(request)
        _, snap = _fulfil_snapshot(request, numbers)
    except ValueError as exc:
        return _fulfil_error(exc)
    buf = io.BytesIO()
    neutralise_formulas(F.build_workbook(snap, **cov), keep_safe_formulas=True).save(buf)
    resp = HttpResponse(buf.getvalue(),
                        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{F.workbook_filename(snap)}"'
    return resp

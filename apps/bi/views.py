"""
Owner BI API (/api/bi/). Every view: [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]
(role lock + named-grant lock). Company-level data — no branch scoping (R7 / B-1).

  GET       access/               {can_open, can_manage_grants}
  GET|POST  grants/               named grant holders (admin grant-holders only)
  POST      grants/<id>/revoke/
  GET|POST  lines/                {rows: [line]}; POST adds a balance-sheet line      PATCH lines/<id>/
  GET       actuals/?year=&view=system|official&branch=   the 12-month grid (grid.year_grid)
  GET       actuals/export/?year=&view=                   xlsx (core/export_safety)
  GET       losses/?year=&branch=                         stock losses under gross profit, 12 months
  GET|PUT   official/?year=&period=FY|H1                  {year, period, figures: {code: "amount"}, note}
  GET       official/template/?years=2020,2021            xlsx       POST official/upload/ (file)
  GET       official/balance/?year=&period=               {balanced, difference, ...}
  GET|POST  topups/   PATCH|DELETE topups/<id>/           every change rebuilds its months (audited)
  GET       branch-history/   PATCH branch-history/<id>/  source → manual, rebuilds affected months
  GET       recon/?year=      PUT recon/<year>/<line_code>/note/
  GET       backfill/         {counts, rows}             GET reference-plans/ {rows}
S2 (debt & cash):
  GET|POST  facilities/           list (+ latest month's drawn balance) / create     GET|PATCH facilities/<id>/
  POST      facilities/<id>/rates/        DELETE facilities/<id>/rates/<rate_id>/
  PUT       facilities/<id>/months/<year>/<month>/       the WHOLE month row (replaces it)
  GET       facility-months/template/?year=  xlsx        POST facility-months/upload/ (file)
  GET       loan-outflows/        POST loan-outflows/<id>/convert/  {facility_id}
  GET       cash/?year=           PUT|DELETE cash/<year>/<month>/<field>/  {amount, note}
  GET       ratios/?year=         GET debt-cash/export/?year=   xlsx (three sheets)
Lists answer {rows: [...]}. Money goes out as strings (Decimal), never floats. Errors: core.errors.public_error.
"""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.audit.models import AuditLog
from core.errors import public_error
from core.permissions import matrix_permission

from . import access, actuals, debt, debt_export, grid, losses, official, ratios, recon, working_capital
from .access import BiAccessPermission
from .models import (BackfillMonth, BiAccess, BiLine, BranchHistory, Facility, FacilityMonth, FacilityRate,
                     OfficialFigure, ReferencePlan, TopUp)
from .serializers import (YEAR_MAX, YEAR_MIN, BiLineSerializer, BranchHistorySerializer, FacilityInputSerializer,
                          TopUpSerializer, affected_months, facility_json, facility_month_json, facility_rate_json,
                          history_snapshot, instalment_json, jsonable, ratio_months_json, topup_snapshot,
                          used_line_ids)

BI = [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]
BI_EXPORT = [IsAuthenticated, matrix_permission('bi', get=('export',)), BiAccessPermission]
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
BI_UPLOAD_MAX_BYTES = 5 * 1024 * 1024


def _deny():
    return Response({'detail': 'ليس لديك صلاحية — Not allowed'}, status=status.HTTP_403_FORBIDDEN)


def _bad(msg):
    return Response({'detail': msg}, status=status.HTTP_400_BAD_REQUEST)


def _grant_json(g):
    return {'id': g.id, 'staff_id': g.staff_id, 'staff_name': g.staff.full_name, 'role': g.staff.role,
            'note': g.note, 'granted_by': g.granted_by.full_name if g.granted_by_id else '',
            'granted_at': g.granted_at, 'revoked_by': g.revoked_by.full_name if g.revoked_by_id else '',
            'revoked_at': g.revoked_at}


@api_view(['GET'])
@permission_classes(BI)
def access_info(request):
    profile = request.user.staff_profile
    return Response({'can_open': True, 'can_manage_grants': access.can_manage_grants(profile)})


@api_view(['GET', 'POST'])
@permission_classes(BI)
def grants(request):
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny()
    if request.method == 'GET':
        qs = BiAccess.objects.select_related('staff__user', 'granted_by__user', 'revoked_by__user')[:200]
        return Response({'rows': [_grant_json(g) for g in qs]})
    from apps.users.models import StaffProfile
    try:
        staff_id = int(request.data.get('staff_id'))
    except (TypeError, ValueError):
        return _bad('معرّف الموظف غير صالح — invalid staff_id')
    staff = StaffProfile.objects.filter(pk=staff_id, is_active=True).select_related('user').first()
    if staff is None:
        return _bad('موظف غير موجود — unknown staff')
    if BiAccess.objects.filter(staff=staff, revoked_at__isnull=True).exists():
        return _bad('لديه الصلاحية بالفعل — already granted')
    try:
        g = access.grant(staff, profile, request.data.get('note') or '')
    except IntegrityError:                     # a concurrent grant won the unique constraint
        return _bad('لديه الصلاحية بالفعل — تم منحها للتو')
    return Response(_grant_json(g), status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes(BI)
def grant_revoke(request, pk):
    profile = request.user.staff_profile
    if not access.can_manage_grants(profile):
        return _deny()
    g = BiAccess.objects.filter(pk=pk, revoked_at__isnull=True).select_related('staff__user').first()
    if g is None:
        return Response({'detail': 'غير موجود — Not found'}, status=status.HTTP_404_NOT_FOUND)
    access.revoke(g.staff, profile)
    g.refresh_from_db()
    return Response(_grant_json(g))


# ── shared helpers ──────────────────────────────────────────────────────────────────────────────────

class _BadParam(ValueError):
    pass


def _year(value):
    try:
        y = int(value)
    except (TypeError, ValueError):
        raise _BadParam('السنة غير صالحة — invalid year')
    if not YEAR_MIN <= y <= YEAR_MAX:
        raise _BadParam('السنة خارج النطاق — year out of range')
    return y


def _period(value):
    value = value or 'FY'
    if value not in ('FY', 'H1'):
        raise _BadParam('الفترة يجب أن تكون FY أو H1')
    return value


def _branch(value):
    """BI is company-level (R7 / B-1) and gated by the BI grant: `branch` is a filter of the owners'
    company view, not a branch-scope decision, so core/branch_scope does not apply."""
    if value in (None, ''):
        return None
    from apps.branches.models import Branch
    try:
        return Branch.objects.get(pk=int(value))
    except (TypeError, ValueError, Branch.DoesNotExist):
        raise _BadParam('فرع غير معروف — unknown branch')


def _s(v):
    return None if v is None else str(v)


def _months_text(months):
    return [f'{y}-{m:02d}' for y, m in sorted(months)]


def _xlsx(content: bytes, filename: str) -> HttpResponse:
    out = HttpResponse(content, content_type=XLSX)
    out['Content-Disposition'] = f'attachment; filename="{filename}"'
    return out


def _rebuild(months):
    """Rebuild ActualMonth for each (year, month), inside the caller's transaction."""
    for y, m in sorted(set(months)):
        actuals.build_month(y, m)


def _topup_months(t) -> set:
    return {(t.year, t.month)} if t.month else {(t.year, m) for m in range(1, 13)}


def _not_found():
    return Response({'detail': 'غير موجود — Not found'}, status=status.HTTP_404_NOT_FOUND)


# ── lines ───────────────────────────────────────────────────────────────────────────────────────────

def _line_audit(action, by, line, before):
    # The line catalogue is configuration: audited under the settings actions (there is no BI line action).
    after = dict(BiLineSerializer(line, context={'used_line_ids': set()}).data)
    AuditLog.log(action, user=by, obj=line, old_data=before, new_data=after,
                 extra={'module': 'bi', 'line': line.code}, note=f'bi line {line.code}')


@api_view(['GET', 'POST'])
@permission_classes(BI)
def lines(request):
    if request.method == 'GET':
        ctx = {'used_line_ids': used_line_ids()}
        return Response({'rows': BiLineSerializer(BiLine.objects.order_by('order'), many=True, context=ctx).data})
    ser = BiLineSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    with transaction.atomic():
        line = ser.save()
        _line_audit('settings_created', request.user.staff_profile, line, None)
    return Response(BiLineSerializer(line).data, status=status.HTTP_201_CREATED)


@api_view(['PATCH'])
@permission_classes(BI)
def line_detail(request, pk):
    line = BiLine.objects.filter(pk=pk).first()
    if line is None:
        return _not_found()
    before = dict(BiLineSerializer(line, context={'used_line_ids': set()}).data)
    ser = BiLineSerializer(line, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    with transaction.atomic():
        line = ser.save()
        _line_audit('settings_changed', request.user.staff_profile, line, before)
    return Response(BiLineSerializer(line).data)


# ── actuals ─────────────────────────────────────────────────────────────────────────────────────────

def _grid_params(request):
    year = _year(request.query_params.get('year'))
    view = request.query_params.get('view') or 'system'
    if view not in grid.VIEWS:
        raise _BadParam('العرض يجب أن يكون system أو official')
    return year, view


@api_view(['GET'])
@permission_classes(BI)
def actuals_grid(request):
    try:
        year, view = _grid_params(request)
        branch = _branch(request.query_params.get('branch'))
    except _BadParam as e:
        return _bad(str(e))
    return Response(grid.year_grid(year, view=view, branch=branch))


@api_view(['GET'])
@permission_classes(BI_EXPORT)
def actuals_export(request):
    try:
        year, view = _grid_params(request)
        branch = _branch(request.query_params.get('branch'))     # same filter as actuals/ (company-level module)
    except _BadParam as e:
        return _bad(str(e))
    suffix = f'-branch{branch.pk}' if branch is not None else ''
    return _xlsx(grid.export_xlsx(year, view, branch=branch), f'bi-actuals-{year}-{view}{suffix}.xlsx')


@api_view(['GET'])
@permission_classes(BI)
def losses_grid(request):
    """F4: from gross profit to what was really kept, per month (losses.year_losses_grid)."""
    try:
        year = _year(request.query_params.get('year'))
        branch = _branch(request.query_params.get('branch'))     # same filter as actuals/ (company-level module)
    except _BadParam as e:
        return _bad(str(e))
    return Response(losses.year_losses_grid(year, branch=branch))


# ── official figures ───────────────────────────────────────────────────────────────────────────────

def _official_json(year, period):
    figs = OfficialFigure.objects.filter(year=year, period=period).select_related('line')
    return {'year': year, 'period': period, 'figures': {f.line.code: str(f.amount) for f in figs},
            'note': official.period_note(year, period)}


@api_view(['GET', 'PUT'])
@permission_classes(BI)
def official_figures(request):
    """PUT is a partial update: only the codes present in `figures` change ('' clears one);
    `figures: {}` changes only the note (set on every figure of the year / period)."""
    src = request.query_params if request.method == 'GET' else request.data
    try:
        year = _year(request.query_params.get('year') or src.get('year'))
        period = _period(src.get('period'))
    except _BadParam as e:
        return _bad(str(e))
    if request.method == 'GET':
        return Response(_official_json(year, period))
    figures = request.data.get('figures', {})
    if not isinstance(figures, dict):
        return _bad('figures: {code: amount}')
    note = request.data.get('note')
    note = None if note is None else str(note)[:255]
    parsed = {}
    for code, value in figures.items():
        if value is None or str(value).strip() == '':
            parsed[code] = None
            continue
        try:
            parsed[code] = official.money(value)
        except official.FigureError as e:
            return _bad(f'{code}: {e}')
    current_note = official.period_note(year, period)
    if (not parsed and note and note != current_note
            and not OfficialFigure.objects.filter(year=year, period=period).exists()):
        return _bad('أدخل رقماً واحداً على الأقل قبل ملاحظة المصدر')
    profile = request.user.staff_profile
    try:
        with transaction.atomic():
            for code, amount in parsed.items():
                if amount is None:
                    official.clear_figure(year, period, code, by=profile)
                else:
                    official.set_figure(year, period, code, amount, by=profile,
                                        note=note if note is not None else current_note)
            if note is not None:
                official.set_period_note(year, period, note, by=profile)
    except official.FigureError as e:
        return _bad(str(e))
    return Response(_official_json(year, period))


@api_view(['GET'])
@permission_classes(BI_EXPORT)
def official_template(request):
    raw = request.query_params.get('years') or str(timezone.localdate().year - 1)
    try:
        years = sorted({_year(y.strip()) for y in raw.split(',') if y.strip()})
    except _BadParam as e:
        return _bad(str(e))
    if not years or len(years) > 30:
        return _bad('اختر من سنة إلى 30 سنة')
    return _xlsx(official.template_xlsx(years), 'bi-official-template.xlsx')


@api_view(['POST'])
@permission_classes(BI)
def official_upload(request):
    f = request.FILES.get('file')
    if f is None:
        return Response({'detail': 'اختر ملف إكسل', 'rows': []}, status=status.HTTP_400_BAD_REQUEST)
    if f.size > upload_max_bytes():      # before openpyxl reads it into memory
        return Response({'detail': f'الملف أكبر من {upload_max_bytes() // (1024 * 1024)} ميجا — file too large',
                         'rows': []}, status=status.HTTP_400_BAD_REQUEST)
    result = official.load_xlsx(f, by=request.user.staff_profile)
    if result['errors']:
        rows = [{'row': e.get('row'), 'col': e.get('col'), 'error': e.get('message')} for e in result['errors']]
        return Response({'detail': 'الملف به أخطاء — لم يُحفظ أي رقم', 'rows': rows},
                        status=status.HTTP_400_BAD_REQUEST)
    return Response({'saved': result['saved']})


@api_view(['GET'])
@permission_classes(BI)
def official_balance(request):
    try:
        year = _year(request.query_params.get('year'))
        period = _period(request.query_params.get('period'))
    except _BadParam as e:
        return _bad(str(e))
    b = official.balance_status(year, period)
    return Response({'year': year, 'period': period, 'balanced': b['balanced'], 'difference': _s(b['difference']),
                     'assets': _s(b['assets']), 'liabilities': _s(b['liabilities']), 'equity': _s(b['equity']),
                     'missing': b['missing']})


# ── top-ups ─────────────────────────────────────────────────────────────────────────────────────────

def upload_max_bytes() -> int:
    """The official-figures workbook cap: BI_UPLOAD_MAX_BYTES (5 MB), never above MAX_UPLOAD_FILE_SIZE."""
    from core.upload_safety import max_upload_bytes
    return min(BI_UPLOAD_MAX_BYTES, max_upload_bytes())


def _conflict(request, exc):
    """A concurrent rebuild of the same month won a unique constraint: nothing was saved, try again."""
    return Response({'detail': f'تعديل متزامن على نفس الأشهر — أعد المحاولة ({public_error(request, exc)})'},
                    status=status.HTTP_409_CONFLICT)


def _rebuild_failed(request, exc):
    return _bad(f'تعذّر إعادة حساب الأشهر — لم يُحفظ التعديل ({public_error(request, exc)})')


def _topup_audit(by, t, before, after, op, months):
    AuditLog.log('bi_topup_changed', user=by, obj=t, old_data=before, new_data=after,
                 extra={'op': op, 'months': _months_text(months)},
                 note=f'{t.line.code} {t.year}-{t.month or "year"}')


@api_view(['GET', 'POST'])
@permission_classes(BI)
def topups(request):
    if request.method == 'GET':
        qs = TopUp.objects.select_related('line', 'entered_by__user').order_by('-year', 'month', 'pk')
        return Response({'rows': TopUpSerializer(qs, many=True).data})
    ser = TopUpSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    profile = request.user.staff_profile
    try:
        with transaction.atomic():
            t = ser.save(entered_by=profile)
            months = _topup_months(t)
            _rebuild(months)
            _topup_audit(profile, t, None, topup_snapshot(t), 'create', months)
    except IntegrityError as exc:
        return _conflict(request, exc)
    except ValueError as exc:
        return _rebuild_failed(request, exc)
    return Response(TopUpSerializer(t).data, status=status.HTTP_201_CREATED)


@api_view(['PATCH', 'DELETE'])
@permission_classes(BI)
def topup_detail(request, pk):
    t = TopUp.objects.select_related('line').filter(pk=pk).first()
    if t is None:
        return _not_found()
    profile = request.user.staff_profile
    before, old_months = topup_snapshot(t), _topup_months(t)
    if request.method == 'DELETE':
        try:
            with transaction.atomic():
                _topup_audit(profile, t, before, None, 'delete', old_months)
                t.delete()
                _rebuild(old_months)
        except IntegrityError as exc:
            return _conflict(request, exc)
        except ValueError as exc:
            return _rebuild_failed(request, exc)
        return Response(status=status.HTTP_204_NO_CONTENT)
    ser = TopUpSerializer(t, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            t = ser.save()
            months = old_months | _topup_months(t)
            _rebuild(months)
            _topup_audit(profile, t, before, topup_snapshot(t), 'update', months)
    except IntegrityError as exc:
        return _conflict(request, exc)
    except ValueError as exc:
        return _rebuild_failed(request, exc)
    return Response(TopUpSerializer(t).data)


# ── branch history ─────────────────────────────────────────────────────────────────────────────────

@api_view(['GET'])
@permission_classes(BI)
def branch_history(request):
    # HQ and the legacy call-centre branch are not BI branches: hide their derived rows (manual rows stay)
    qs = (BranchHistory.objects.select_related('branch')
          .exclude(branch_id__in=actuals.company_level_ids(), source='derived')
          .order_by('branch__softech_branch_id', 'pk'))
    return Response({'rows': BranchHistorySerializer(qs, many=True).data})


@api_view(['PATCH'])
@permission_classes(BI)
def branch_history_detail(request, pk):
    h = BranchHistory.objects.select_related('branch').filter(pk=pk).first()
    if h is None:
        return _not_found()
    before, old_span = history_snapshot(h), (h.opened, h.closed)
    ser = BranchHistorySerializer(h, data=request.data, partial=True)
    ser.is_valid(raise_exception=True)
    profile = request.user.staff_profile
    try:
        with transaction.atomic():
            h = ser.save(source='manual')
            months = affected_months(old_span, (h.opened, h.closed), timezone.localdate())
            _rebuild(months)
            AuditLog.log('bi_branch_history_changed', user=profile, obj=h, old_data=before,
                         new_data=history_snapshot(h),
                         extra={'branch_id': h.branch_id, 'months': _months_text(months)},
                         note=f'branch {h.branch.softech_branch_id}')
    except IntegrityError as exc:
        return _conflict(request, exc)
    except ValueError as exc:
        return _rebuild_failed(request, exc)
    return Response(BranchHistorySerializer(h).data)


# ── reconciliation ─────────────────────────────────────────────────────────────────────────────────

@api_view(['GET'])
@permission_classes(BI)
def recon_rows(request):
    try:
        year = _year(request.query_params.get('year'))
    except _BadParam as e:
        return _bad(str(e))
    rows = [{**{k: (_s(v) if isinstance(v, Decimal) else v) for k, v in r.items()},
             'label': r['label_ar'], 'stale': r['note_stale']} for r in recon.year_rows(year)]
    return Response({'year': year, 'rows': rows})


@api_view(['PUT'])
@permission_classes(BI)
def recon_note(request, year, line_code):
    try:
        year = _year(year)
    except _BadParam as e:
        return _bad(str(e))
    if not BiLine.objects.filter(code=line_code, kind='is').exists():
        return _bad('بند غير معروف في قائمة الدخل')
    text = str(request.data.get('explanation') or '').strip()[:4000]
    note = recon.set_note(year, line_code, text, by=request.user.staff_profile)
    return Response({'year': year, 'line': line_code, 'explanation': note.explanation,
                     'difference_at_note': _s(note.difference_at_note)})


# ── back-fill progress, reference plans ────────────────────────────────────────────────────────────

@api_view(['GET'])
@permission_classes(BI)
def backfill(request):
    counts = dict.fromkeys(('done', 'pending', 'failed', 'no_source'), 0)
    for r in BackfillMonth.objects.values('status').annotate(n=Count('pk')):
        counts[r['status']] = r['n']
    rows = [{'year': b.year, 'month': b.month, 'status': b.status, 'rows': b.rows, 'error': b.error,
             'ran_at': b.ran_at} for b in BackfillMonth.objects.order_by('-year', '-month')]
    return Response({'counts': counts, 'rows': rows})


@api_view(['GET'])
@permission_classes(BI)
def reference_plans(request):
    rows = [{'id': p.id, 'name': p.name, 'source_file': p.source_file, 'years': p.years,
             'assumptions_text': p.assumptions_text, 'imported_at': p.imported_at}
            for p in ReferencePlan.objects.order_by('name')]
    return Response({'rows': rows})


# ── S2: debt & cash ────────────────────────────────────────────────────────────────────────────────
# Company-level like the rest of BI (R7 / B-1): the two locks are the whole gate, no branch scoping.

def _year_or_current(value):
    return _year(value) if value not in (None, '') else timezone.localdate().year


def _errors_of(exc: DjangoValidationError) -> dict:
    """A Django ValidationError as {field: [messages]} ('__all__' for model-wide ones)."""
    if hasattr(exc, 'error_dict'):
        return {k: [str(m) for m in v] for k, v in exc.message_dict.items()}
    return {'__all__': [str(m) for m in exc.messages]}


def _object_body(request):
    """The request body when it is a JSON object (or form data), else None (the caller answers 400)."""
    return request.data if isinstance(request.data, Mapping) else None


def _bad_body():
    return _bad('الجسم يجب أن يكون كائناً — body must be a JSON object')


def _facility_errors(errors: dict):
    return Response({'errors': errors}, status=status.HTTP_400_BAD_REQUEST)


def _latest_months(facility_ids=None) -> dict:
    """{facility_id: newest FacilityMonth}: one query (DISTINCT ON)."""
    qs = FacilityMonth.objects.order_by('facility_id', '-year', '-month').distinct('facility_id')
    if facility_ids is not None:
        qs = qs.filter(facility_id__in=facility_ids)
    return {m.facility_id: m for m in qs}


@api_view(['GET', 'POST'])
@permission_classes(BI)
def facilities(request):
    if request.method == 'GET':
        rows = list(Facility.objects.order_by('code'))
        latest = _latest_months()
        return Response({'rows': [facility_json(f, latest.get(f.id)) for f in rows]})
    return _save_facility(request, None)


def _save_facility(request, pk):
    ser = FacilityInputSerializer(data=request.data)
    if not ser.is_valid():
        return _facility_errors({k: [str(m) for m in v] for k, v in ser.errors.items()})
    try:
        f = debt.save_facility(ser.validated_data, by=request.user.staff_profile, pk=pk)
    except DjangoValidationError as exc:
        return _facility_errors(_errors_of(exc))
    return Response(facility_json(f, _latest_months([f.id]).get(f.id)),
                    status=status.HTTP_201_CREATED if pk is None else status.HTTP_200_OK)


@api_view(['GET', 'PATCH'])
@permission_classes(BI)
def facility_detail(request, pk):
    f = Facility.objects.filter(pk=pk).first()
    if f is None:
        return _not_found()
    if request.method == 'PATCH':
        return _save_facility(request, f.pk)
    months = FacilityMonth.objects.filter(facility=f).order_by('-year', '-month')
    raw_year = request.query_params.get('year')
    if raw_year not in (None, ''):
        try:
            months = months.filter(year=_year(raw_year))      # a chosen year: all of its rows, any count
        except _BadParam as e:
            return _bad(str(e))
    else:
        months = months[:24]
    out = facility_json(f, _latest_months([f.id]).get(f.id))
    out['rates'] = [facility_rate_json(r) for r in FacilityRate.objects.filter(facility=f)
                    .order_by('effective_from')]
    out['months'] = [facility_month_json(m) for m in months]
    out['schedule'] = [instalment_json(i) for i in debt.schedule(f)[:120]]
    return Response(out)


@api_view(['POST'])
@permission_classes(BI)
def facility_rates(request, pk):
    f = Facility.objects.filter(pk=pk).first()
    if f is None:
        return _not_found()
    if _object_body(request) is None:
        return _bad_body()
    try:
        effective_from = date.fromisoformat(str(request.data.get('effective_from') or ''))
    except ValueError:
        return _bad('تاريخ السريان غير صالح — invalid effective_from')
    raw = request.data.get('reference_rate')
    try:
        reference = Decimal(str(raw).strip())
        if isinstance(raw, bool) or not reference.is_finite() or not 0 <= reference < 1000:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        return _bad('السعر المرجعي غير صالح (نسبة مئوية بين 0 و 1000) — invalid reference_rate')
    rate = debt.save_rate(f, effective_from, reference, by=request.user.staff_profile,
                          note=str(request.data.get('note') or ''))
    return Response(facility_rate_json(rate), status=status.HTTP_201_CREATED)


@api_view(['DELETE'])
@permission_classes(BI)
def facility_rate_delete(request, pk, rate_id):
    rate = FacilityRate.objects.select_related('facility').filter(pk=rate_id, facility_id=pk).first()
    if rate is None:
        return _not_found()
    debt.delete_rate(rate, by=request.user.staff_profile)
    return Response(status=status.HTTP_204_NO_CONTENT)


MONTH_AMOUNTS = ('drawn_balance', 'interest', 'principal_paid', 'fees')


@api_view(['PUT'])
@permission_classes(BI)
def facility_month(request, pk, year, month):
    """Upsert one month. The body is the WHOLE row: an amount left out is 0 (it replaces the row, so a
    figure the bank did not charge is not carried over from an older entry)."""
    f = Facility.objects.filter(pk=pk).first()
    if f is None:
        return _not_found()
    data = _object_body(request)
    if data is None:
        return _bad_body()
    if data.get('drawn_balance') in (None, ''):
        return _bad('الرصيد المسحوب مطلوب — drawn_balance is required')
    values = {k: (data.get(k) if data.get(k) not in (None, '') else '0') for k in MONTH_AMOUNTS}
    values['note'] = str(data.get('note') or '')
    try:
        row = debt.save_month(f, year, month, values, by=request.user.staff_profile)
    except official.FigureError as e:
        return _bad(str(e))
    return Response(facility_month_json(row))


@api_view(['GET'])
@permission_classes(BI_EXPORT)
def facility_months_template(request):
    try:
        year = _year_or_current(request.query_params.get('year'))
    except _BadParam as e:
        return _bad(str(e))
    return _xlsx(debt.template_xlsx(year), f'bi-facility-months-{year}.xlsx')


@api_view(['POST'])
@permission_classes(BI)
def facility_months_upload(request):
    f = request.FILES.get('file')
    if f is None:
        return Response({'detail': 'اختر ملف إكسل', 'rows': []}, status=status.HTTP_400_BAD_REQUEST)
    if f.size > upload_max_bytes():
        return Response({'detail': f'الملف أكبر من {upload_max_bytes() // (1024 * 1024)} ميجا — file too large',
                         'rows': []}, status=status.HTTP_400_BAD_REQUEST)
    result = debt.load_xlsx(f, by=request.user.staff_profile)
    if not result['ok']:
        rows = [{'row': e.get('row'), 'error': e.get('message')} for e in result['errors']]
        return Response({'detail': 'الملف به أخطاء — لم يُحفظ أي رقم', 'rows': rows},
                        status=status.HTTP_400_BAD_REQUEST)
    return Response({'saved': result['saved']})


@api_view(['GET'])
@permission_classes(BI)
def loan_outflows(request):
    return Response({'rows': jsonable(debt.loan_outflows())})


@api_view(['POST'])
@permission_classes(BI)
def loan_outflow_convert(request, pk):
    data = _object_body(request)
    if data is None:
        return _bad_body()
    raw = data.get('facility_id')
    if isinstance(raw, bool) or not (isinstance(raw, int) or (isinstance(raw, str) and raw.isascii()
                                                              and raw.isdigit())):
        return _bad('معرّف التسهيل غير صالح — invalid facility_id')
    facility = Facility.objects.filter(pk=int(raw)).first()
    if facility is None:
        return _bad('تسهيل غير موجود — unknown facility')
    try:
        debt.convert_loan_outflow(pk, facility, by=request.user.staff_profile)
    except official.FigureError as e:            # not found / not a loan / inactive / facility not active
        return _bad(str(e))
    return Response({'converted': pk, 'facility': facility.code})


@api_view(['GET'])
@permission_classes(BI)
def cash(request):
    try:
        year = _year_or_current(request.query_params.get('year'))
    except _BadParam as e:
        return _bad(str(e))
    return Response({'year': year, 'months': jsonable(working_capital.year_rows(year)['months'])})


@api_view(['PUT', 'DELETE'])
@permission_classes(BI)
def cash_entry(request, year, month, field):
    by = request.user.staff_profile
    if request.method == 'PUT' and _object_body(request) is None:
        return _bad_body()
    try:
        if request.method == 'DELETE':
            working_capital.clear_entered(year, month, field, by=by)
            return Response(status=status.HTTP_204_NO_CONTENT)
        row = working_capital.set_entered(year, month, field, request.data.get('amount'), by=by,
                                          note=str(request.data.get('note') or ''))
    except official.FigureError as e:
        return _bad(str(e))
    return Response({'year': row.year, 'month': row.month, 'field': row.field, 'amount': str(row.amount),
                     'source': row.source, 'note': row.note})


@api_view(['GET'])
@permission_classes(BI)
def bank_ratios(request):
    try:
        year = _year_or_current(request.query_params.get('year'))
    except _BadParam as e:
        return _bad(str(e))
    return Response({'year': year, 'months': ratio_months_json(ratios.year_rows(year)['months'])})


@api_view(['GET'])
@permission_classes(BI_EXPORT)
def debt_cash_export(request):
    try:
        year = _year_or_current(request.query_params.get('year'))
    except _BadParam as e:
        return _bad(str(e))
    return _xlsx(debt_export.export_xlsx(year), f'bi-debt-cash-{year}.xlsx')

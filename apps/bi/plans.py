"""Owner BI S3a — the plan lifecycle: draft → approved → locked, revisions, one audit row per write.

Only a draft can change. Approving needs the owner (admin with a grant) and a stored run for the
current inputs hash. Company-level data (R7 / B-1); nothing here reads SOFTECH."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog

from . import access
from .models import Plan, PlanAssumption, PlanEvent, PlanOpening, PlanRun
from .official import FigureError, _staff_audit

PLAN_FIELDS = ['name', 'kind', 'base_year', 'base_month', 'horizon_months', 'note']
SNAP_FIELDS = PLAN_FIELDS + ['status', 'version', 'parent_id', 'approved_by_id', 'approved_at']


class PlanError(FigureError):
    """User-facing (Arabic) refusal."""


def _snap(plan):
    return {f: (None if getattr(plan, f) is None else str(getattr(plan, f))) for f in SNAP_FIELDS}


def require_draft(plan) -> None:
    if plan.status != 'draft':
        raise PlanError('الخطة معتمدة أو مقفلة — أنشئ نسخة معدلة لتغييرها')


def _locked(plan):
    """Re-read the plan row under a lock so two writers cannot race on its status."""
    return Plan.objects.select_for_update().get(pk=plan.pk)


FIELD_TEXT = {
    'name': 'اسم الخطة مطلوب (حتى 200 حرف)',
    'kind': 'نوع الخطة غير صالح',
    'base_year': 'سنة الأساس يجب أن تكون بين 2020 و 2100',
    'base_month': 'شهر الأساس يجب أن يكون من 1 إلى 12',
    'horizon_months': 'مدة الخطة يجب أن تكون من 1 إلى 72 شهرًا',
    'note': 'الملاحظة غير صالحة',
    '__all__': 'توجد خطة بنفس الاسم والنسخة',
}


def _validate(plan):
    """Model validation with Arabic refusals (default Django messages are English)."""
    if isinstance(plan.name, str):
        plan.name = plan.name.strip()
    try:
        plan.full_clean(exclude=['parent', 'approved_by', 'entered_by'])
    except ValidationError as e:
        errs = e.message_dict
        order = ['name', 'kind', 'base_year', 'base_month', 'horizon_months', 'note', '__all__']
        keys = [k for k in order if k in errs] + [k for k in errs if k not in order]
        raise PlanError('؛ '.join(FIELD_TEXT.get(k, f'قيمة غير صالحة في الحقل: {k}') for k in keys))


def _seed_opening(plan, by) -> int:
    from . import plan_assumptions  # lazy: plan_assumptions imports this module at load time
    return plan_assumptions.seed_opening(plan, by=by)


def _plan_shifts():
    from . import plan_shifts  # lazy: plan_shifts imports this module at load time
    return plan_shifts


def plan_months(plan) -> list:
    """The plan's months, oldest first: the `horizon_months` months AFTER the base month."""
    out, y, m = [], plan.base_year, plan.base_month
    for _ in range(plan.horizon_months):
        m += 1
        if m > 12:
            y, m = y + 1, 1
        out.append((y, m))
    return out


def create(data: dict, *, by) -> Plan:
    plan = Plan(entered_by=_staff_audit(by))
    for k in PLAN_FIELDS:
        if k in data:
            setattr(plan, k, data[k])
    _validate(plan)
    with transaction.atomic():
        plan.save()
        _seed_opening(plan, by)
        _plan_shifts().seed(plan, by)
        AuditLog.log('bi_plan_changed', user=_staff_audit(by), obj=plan, old_data=None,
                     new_data=_snap(plan), note=plan.name)
    return plan


BASIS_FIELDS = ('base_year', 'base_month', 'horizon_months')


def _basis_changes(plan, data) -> bool:
    for k in BASIS_FIELDS:
        if k in data:
            try:
                if int(data[k]) == getattr(plan, k):
                    continue
            except (TypeError, ValueError):
                pass
            return True
    return False


def _has_children(plan) -> bool:
    return plan.assumptions.exists() or plan.events.exists() or plan.openings.exists()


def update(plan, data: dict, *, by) -> Plan:
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        changes_basis = _basis_changes(plan, data)
        if changes_basis and _has_children(plan):
            raise PlanError('لا يمكن تغيير سنة الأساس أو شهره أو مدة الخطة بعد إدخال افتراضات أو أحداث أو أرصدة '
                            'افتتاحية — احذفها أولًا أو أنشئ خطة جديدة')
        before = _snap(plan)
        for k in PLAN_FIELDS:
            if k in data:
                setattr(plan, k, data[k])
        plan.entered_by = _staff_audit(by)
        _validate(plan)
        plan.save()
        if changes_basis:
            _seed_opening(plan, by)
        AuditLog.log('bi_plan_changed', user=_staff_audit(by), obj=plan, old_data=before,
                     new_data=_snap(plan), note=plan.name)
    return plan


def delete(plan, *, by) -> None:
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        if plan.revisions.exists():
            raise PlanError('لا يمكن حذف خطة لها نسخ معدلة')
        before = _snap(plan)
        AuditLog.log('bi_plan_changed', user=_staff_audit(by), obj=plan, old_data=before,
                     new_data=None, note=f'delete {plan.name}')
        plan.delete()


def revise(plan, *, by) -> Plan:
    with transaction.atomic():
        src = _locked(plan)
        if src.status != 'approved':
            raise PlanError('النسخة المعدلة تُنشأ من خطة معتمدة فقط')
        if src.revisions.filter(status='draft').exists():
            raise PlanError('توجد نسخة معدلة قيد الإعداد لهذه الخطة')
        staff = _staff_audit(by)
        new = Plan.objects.create(
            name=src.name, kind=src.kind, base_year=src.base_year, base_month=src.base_month,
            horizon_months=src.horizon_months, note=src.note, status='draft',
            version=(Plan.objects.filter(name=src.name).order_by('-version').values_list('version', flat=True)
                     .first() or src.version) + 1,
            parent=src, approved_run=None, entered_by=staff)
        for model, rel in ((PlanAssumption, src.assumptions), (PlanEvent, src.events),
                           (PlanOpening, src.openings)):
            rows = list(rel.all())
            for r in rows:
                r.pk = None
                r.plan = new
            model.objects.bulk_create(rows)
        _plan_shifts().copy(src, new)
        AuditLog.log('bi_plan_changed', user=staff, obj=new, old_data=_snap(src), new_data=_snap(new),
                     note=f'revise {src.name} v{src.version} -> v{new.version}')
    return new


def approve(plan, *, by, inputs_hash) -> Plan:
    """`inputs_hash` is a digest, or a callable `f(locked_plan) -> digest`: the view passes the callable so the hash
    is built AFTER the plan row is locked (an edit cannot slip in between the hash and the approval)."""
    if not access.can_manage_grants(by):
        raise PlanError('اعتماد الخطة للمالك فقط')
    with transaction.atomic():
        plan = _locked(plan)
        require_draft(plan)
        if callable(inputs_hash):
            inputs_hash = inputs_hash(plan)
        from .plan_engine import ENGINE_VERSION   # lazy: plan_engine imports plan_assumptions, which imports this
        run = None if not inputs_hash else PlanRun.objects.filter(
            plan=plan, inputs_hash=inputs_hash, engine_version=ENGINE_VERSION).first()
        if run is None:
            raise PlanError('شغّل الخطة أولًا — لا يوجد تشغيل مطابق للمدخلات الحالية')
        before = _snap(plan)
        plan.status = 'approved'
        plan.approved_run = run
        plan.approved_by = _staff_audit(by)
        plan.approved_at = timezone.now()
        plan.save()
        AuditLog.log('bi_plan_status_changed', user=_staff_audit(by), obj=plan, old_data=before,
                     new_data={**_snap(plan), 'inputs_hash': run.inputs_hash, 'run_id': run.id},
                     note=f'approve {plan.name} v{plan.version}')
        if plan.parent_id:
            parent = Plan.objects.select_for_update().get(pk=plan.parent_id)
            if parent.status == 'approved':
                pbefore = _snap(parent)
                parent.status = 'locked'
                parent.save()
                AuditLog.log('bi_plan_status_changed', user=_staff_audit(by), obj=parent, old_data=pbefore,
                             new_data=_snap(parent), note=f'locked by revision v{plan.version}')
    return plan


def lock(plan, *, by) -> Plan:
    if not access.can_manage_grants(by):
        raise PlanError('قفل الخطة للمالك فقط')
    with transaction.atomic():
        plan = _locked(plan)
        if plan.status != 'approved':
            raise PlanError('يُقفل المعتمد فقط')
        before = _snap(plan)
        plan.status = 'locked'
        plan.save()
        AuditLog.log('bi_plan_status_changed', user=_staff_audit(by), obj=plan, old_data=before,
                     new_data=_snap(plan), note=f'lock {plan.name} v{plan.version}')
    return plan

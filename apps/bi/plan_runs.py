"""Owner BI S3a — running a plan: build the inputs, hash them, reuse the stored run for the same hash.

A `blocks_all` problem stops the run (nothing stored). Otherwise one `PlanRun` exists per
(plan, inputs hash, engine version): the same inputs never run twice, and approving a plan needs the run for
the CURRENT hash (plans.approve). The engine is pure; an `EngineError` (the balance sheet does not balance
from its own lines) is reported as a problem, never stored and never a 500.
Company-level data (R7 / B-1); nothing here reads SOFTECH."""
from django.db import IntegrityError, transaction

from apps.audit.models import AuditLog

from . import plan_engine, plan_inputs
from .models import PlanRun
from .official import _staff_audit


def current(plan) -> tuple:
    """(hash, problems) of the plan's inputs as they are now: one full build, no run."""
    inputs, problems = plan_inputs.build(plan)
    return plan_inputs.inputs_hash(inputs), problems


def current_hash(plan) -> str:
    """The hash of the plan's inputs as they are now (a full build, no run)."""
    return current(plan)[0]


def latest(plan):
    return PlanRun.objects.filter(plan=plan).defer('inputs').select_related('ran_by').order_by('-ran_at', '-id').first()


def _runs(plan):
    return PlanRun.objects.filter(plan=plan).defer('inputs').select_related('ran_by')


def shown(plan, current_digest=None):
    """The run the screen shows (spec 8: an approved plan never changes). Not a draft: the run it was approved
    with. A draft: the run for the current inputs and engine version when there is one, else the newest run.
    `current_digest` saves a second build when the caller already has the hash."""
    if plan.status != 'draft':
        return None if plan.approved_run_id is None else _runs(plan).filter(pk=plan.approved_run_id).first()
    digest = current_digest if current_digest is not None else current_hash(plan)
    run = _runs(plan).filter(inputs_hash=digest, engine_version=plan_engine.ENGINE_VERSION).first()
    return run if run is not None else latest(plan)


def is_current(plan, run, current_digest=None) -> bool:
    """A non-draft plan is always current (it never changes); a draft is current when its shown run is for the
    current inputs."""
    if plan.status != 'draft':
        return True
    digest = current_digest if current_digest is not None else current_hash(plan)
    return run is not None and run.inputs_hash == digest and run.engine_version == plan_engine.ENGINE_VERSION


def _audit(plan, by, inputs_hash, run_id, reused, note, blocked=False):
    AuditLog.log('bi_plan_run', user=_staff_audit(by), obj=plan, old_data=None,
                 new_data={'inputs_hash': inputs_hash, 'run_id': run_id, 'reused': reused, 'blocked': blocked},
                 note=note)


def run_plan(plan, *, by) -> dict:
    """{'run_id' | None, 'inputs_hash', 'reused', 'problems', 'results' | None}. A plan that is not a draft
    never runs again: nothing is stored or audited and the run it was approved with comes back."""
    if plan.status != 'draft':
        run = PlanRun.objects.filter(pk=plan.approved_run_id).first() if plan.approved_run_id else None
        return {'run_id': None if run is None else run.id, 'inputs_hash': None if run is None else run.inputs_hash,
                'reused': True, 'problems': [], 'results': None if run is None else run.results}
    inputs, problems = plan_inputs.build(plan)
    digest = plan_inputs.inputs_hash(inputs)
    out = {'run_id': None, 'inputs_hash': digest, 'reused': False, 'problems': problems, 'results': None}
    if any(p['level'] == 'blocks_all' for p in problems):
        _audit(plan, by, digest, None, False, f'{plan.name} blocked', blocked=True)
        return out
    stored = PlanRun.objects.filter(plan=plan, inputs_hash=digest,
                                    engine_version=plan_engine.ENGINE_VERSION).first()
    if stored is not None:
        out.update(run_id=stored.id, reused=True, results=stored.results)
        _audit(plan, by, digest, stored.id, True, f'{plan.name} reused')
        return out
    try:
        results = plan_engine.run(inputs)
    except plan_engine.EngineError as e:
        out['problems'] = problems + [{'level': 'blocks_all', 'code': 'engine_error',
                                       'text': f'تعذر تشغيل المحرك: {e}'}]
        _audit(plan, by, digest, None, False, f'{plan.name} engine error', blocked=True)
        return out
    staff = _staff_audit(by)
    try:
        with transaction.atomic():
            run = PlanRun.objects.create(plan=plan, inputs_hash=digest, inputs=inputs, results=results,
                                         engine_version=plan_engine.ENGINE_VERSION, ran_by=staff,
                                         entered_by=staff)
        reused = False
    except IntegrityError:            # a concurrent run stored the same hash first: reuse it
        run = PlanRun.objects.get(plan=plan, inputs_hash=digest, engine_version=plan_engine.ENGINE_VERSION)
        reused = True
    out.update(run_id=run.id, reused=reused, results=run.results)
    _audit(plan, by, digest, run.id, reused, f'{plan.name} {"reused" if reused else "run"}')
    return out

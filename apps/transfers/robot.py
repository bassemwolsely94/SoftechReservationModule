"""
apps/transfers/robot.py — S3: the screen robot as a route for branch-transfer doc 125 (spec 2026-12-08 §6.2–6.4).

Our code never writes SOFTECH here: it only decides whether the robot may take a transfer (`robot_refusal`)
and, at pack, queues the job the robot's agent will later type through the SOFTECH screen. Imports of
`apps.rpa` stay inside the functions, as writer.py does, so this module loads without the robot app.
"""
from decimal import Decimal

from django.utils import timezone

from config.writers import writer_allowed

SCREEN_KEY = 'issue_125'
FLAG = 'RPA_SOFTECH_ENTRY_ENABLED'

REFUSE_SWITCH_OFF = 'إدخال الروبوت غير مفعّل'
REFUSE_SCREEN_OFF = 'شاشة إذن الصرف غير مفعّلة للروبوت'
REFUSE_NO_RECIPE = 'لا توجد وصفة معتمدة لإذن الصرف بمفاتيح الحفظ والمرجع'
REFUSE_HQ = 'الروبوت غير متاح من المركز الرئيسي'
REFUSE_110 = 'الفرع 110 مغلق — لا تحويل منه أو إليه'
REFUSE_NO_DEVICE = 'لا يوجد جهاز روبوت مسجّل لهذا الفرع'
REFUSE_STRIPS = 'أصناف بالشريط — غير متاحة بالروبوت بعد، استخدم الإدخال اليدوي'

_BEFORE_PACK = ('draft', 'pending', 'approved')


def _screen():
    from apps.rpa.models import RpaScreen
    return RpaScreen.objects.filter(key=SCREEN_KEY).first()


def approved_recipe(screen):
    from apps.rpa.models import RpaRecipe
    return RpaRecipe.objects.filter(screen=screen, status='approved').order_by('-version').first()


def branch_devices(branch_id):
    """Active branch robot PCs of this branch, by label."""
    from apps.rpa.models import RpaDevice
    return RpaDevice.objects.filter(branch_id=branch_id, revoked_at__isnull=True).order_by('label', 'id')


def _has_strips(tr) -> bool:
    from .models import TransferLot
    lots = TransferLot.objects.filter(line__request=tr, unit='strip')
    if tr.status not in _BEFORE_PACK:
        lots = lots.filter(packed_qty__gt=0)
    return lots.exists()


def robot_refusal(tr) -> str:
    """'' when the robot may type this transfer, else the first reason (spec §6.2 order)."""
    from apps.branches.models import HQNotConfigured, hq_code
    from apps.rpa.verifier import branch_lookup_problem
    from apps.rpa.workflow import CLOSED_BRANCH_CODE
    if not writer_allowed(FLAG):
        return REFUSE_SWITCH_OFF
    screen = _screen()
    if screen is None or not screen.enabled or not screen.live:
        return REFUSE_SCREEN_OFF
    recipe = approved_recipe(screen)
    if recipe is None or not recipe.save_keys or not recipe.ref_cells:
        return REFUSE_NO_RECIPE
    sender, receiver = tr.supplying_branch, tr.requesting_branch
    closed = {CLOSED_BRANCH_CODE}
    if any(str(getattr(b, 'softech_branch_id', '') or '').strip() in closed
           or str(getattr(b, 'code', '') or '').strip() in closed for b in (sender, receiver)):
        return REFUSE_110
    try:
        if str(sender.softech_branch_id).strip() == str(hq_code()).strip():
            return REFUSE_HQ
    except HQNotConfigured:
        return REFUSE_HQ
    problem = branch_lookup_problem(sender)
    if problem:
        return problem
    if not branch_devices(sender.pk).exists():
        return REFUSE_NO_DEVICE
    if _has_strips(tr):
        return REFUSE_STRIPS
    return ''


def live_job(tr):
    """The transfer's non-cancelled robot job, or None."""
    from apps.rpa.models import RpaJob
    return RpaJob.objects.filter(transfer=tr).exclude(status='cancelled').order_by('-id').first()


def live_document(tr):
    job = live_job(tr)
    return job.documents.order_by('seq', 'id').first() if job else None


def _merged_lines(tr):
    """One entry per (item, expiry) over lots with packs packed, in packs, in line order."""
    from .models import TransferLot
    merged = {}
    qs = (TransferLot.objects.filter(line__request=tr, packed_qty__gt=0)
          .select_related('line__item').order_by('line_id', 'expiry', 'id'))
    for lot in qs:
        key = (lot.line.item_id, lot.expiry)
        if key not in merged:
            merged[key] = {'item': lot.line.item, 'expiry': lot.expiry, 'qty': Decimal('0')}
        merged[key]['qty'] += Decimal(str(lot.packed_qty))
    return list(merged.values())


def queue_job(tr, profile, request=None):
    """Called inside pack's atomic block with the transfer row locked. Gate '' → the job, its one document
    and its lines (the robot never runs without a person's run request); otherwise no job and the reason in
    `tr.write_error`. The caller saves `write_error`."""
    from apps.audit.models import AuditLog
    from apps.rpa.models import RpaDocument, RpaJob, RpaLine
    reason = robot_refusal(tr)
    if reason:
        tr.write_error = reason
        return None
    screen = _screen()
    recipe = approved_recipe(screen)
    now = timezone.now()
    from . import writer
    job = RpaJob.objects.create(
        screen=screen, branch=tr.supplying_branch, target_branch=tr.requesting_branch, recipe=recipe,
        created_by=profile, approved_by=tr.reviewed_by, store_code=writer._code(tr.supplying_branch),
        source_kind='reshuffle', source_ref=writer.write_key(tr), status='approved', dry_run=False,
        approved_at=now, transfer=tr)
    document = RpaDocument.objects.create(job=job, seq=1, status='approved')
    lines = _merged_lines(tr)
    RpaLine.objects.bulk_create([
        RpaLine(document=document, item=ln['item'], row_no=i, itemcode=str(ln['item'].softech_id).strip()[:40],
                qty=ln['qty'], expiry=ln['expiry'], status='matched')
        for i, ln in enumerate(lines, start=1)])
    tr.write_error = ''
    if AuditLog.log('transfer_robot_queued', user=profile, obj=tr,
                    new_data={'job_id': job.pk, 'document_id': document.pk, 'lines': len(lines),
                              'recipe_version': recipe.version},
                    note='وُضع إذن الصرف في طابور الروبوت', request=request) is None:
        raise RuntimeError('audit write failed')      # I9: inside the pack transaction an unaudited change never commits
    return job

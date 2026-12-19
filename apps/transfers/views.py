"""
apps/transfers/views.py

Transfer Request ViewSet — full state machine + item management + chatter.
NO stock mutations. NO ERP calls. Communication + approval only.
"""
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import viewsets, status
from apps.catalog.wildcard import WildcardSearchFilter
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend

from apps.branches.models import HQNotConfigured
from .models import TransferRequest, TransferRequestItem, TransferRequestMessage
from apps.notifications.phone_alerts import hooks as phone_alert_hooks
from core import branch_scope
from core.pagination import ListPagination
from core.sort_ordering import NullsLastOrderingFilter, explicit_order_by, staff_name_key
from core.sort_rank import branch_label, choice_rank
from core.errors import public_error
from .serializers import (
    TransferRequestListSerializer,
    TransferRequestDetailSerializer,
    TransferRequestCreateSerializer,
    TransferRequestUpdateSerializer,
    TransferRequestItemWriteSerializer,
    TransferRequestMessageSerializer,
    TransferRequestMessageCreateSerializer,
    RejectSerializer,
    RevisionSerializer,
    SendToERPSerializer,
    ApproveSerializer,
    CompleteWithReceiptSerializer,
    LotsBodySerializer,
    PackSerializer,
)
from . import approval, stock_view, workflow
from .transitions import TransitionRefused, transition
from apps.audit.models import AuditLog
from apps.users import roles


def _profile(request):
    return getattr(request.user, 'staff_profile', None)


def _is_hq(profile):
    """HQ-wide oversight roles."""
    return profile and profile.role in ('admin', 'purchasing', 'call_center')

def _on_side(profile, branch_id):
    """Is `branch_id` one of this user's own branches — for the workflow side checks below?
    Branch staff: home + allowed − restricted (core.branch_scope). An all-branch role (supervisor,
    quality manager…) keeps its home-branch side only: seeing every branch (B-3) does not make it
    the requesting / supplying side of every transfer — that stays with the HQ lists above."""
    if not branch_id:
        return False
    ids = branch_scope.branch_ids(profile)
    if ids is None:
        return profile.branch_id == branch_id
    return branch_id in ids


def _can_supply_side(profile, tr):
    """Supplying branch staff + admin/purchasing can approve/reject/send-to-ERP."""
    if not profile:
        return False
    if profile.role in ('admin', 'purchasing'):
        return True
    return _on_side(profile, tr.supplying_branch_id)

def _can_request_side(profile, tr):
    """Requesting branch staff + HQ can submit/edit/complete/cancel."""
    if not profile:
        return False
    if _is_hq(profile):
        return True
    return _on_side(profile, tr.requesting_branch_id)


def _visible_transfers(qs, user):
    """Owner decision 3: a branch sees a transfer when it is the requesting OR the supplying side.
    Batch 5: through the one helper — all-branch roles (B-3) see all."""
    ids = branch_scope.branch_ids(user)
    if ids is None:
        return qs
    return qs.filter(Q(requesting_branch_id__in=ids) | Q(supplying_branch_id__in=ids))


def _write_payload(outcome):
    return {'kind': outcome.kind, 'docnumber': outcome.docnumber, 'detail': outcome.detail}


def _hq_blocked_payload():
    """R9: no HQ configured → the direct write is blocked, never a 500."""
    from . import writer
    return {'kind': 'blocked', 'docnumber': None, 'detail': writer.REFUSE_HQ}


def _system_log(request_obj, message):
    TransferRequestMessage.log_system(request_obj, message)


def _notify(transfer_request, title, body, notif_type, *, branch=None, include_admins=True, dedup_key=None):
    """
    Fire in-app notification — non-fatal wrapper.

    branch: Branch instance to notify (defaults to supplying_branch).
            Pass requesting_branch for response notifications (approve/reject/revision).
    include_admins: also notifies admin/purchasing roles via send_to_branch's include_admins flag.
    dedup_key: defaults to '<notif_type>_<id>'; a notice that must not be swallowed by an earlier one of the
            same type within the dedup window passes its own (S2 D1: the 125-written notice).

    Uses Notification.send_to_branch() so WS push, dedup, and NotificationLog all work.
    """
    try:
        from apps.notifications.models import Notification
        target_branch = branch or transfer_request.supplying_branch
        if target_branch:
            Notification.send_to_branch(
                branch=target_branch,
                notification_type=notif_type,
                title=title,
                body=body or '',
                transfer_id=transfer_request.id,
                dedup_key=dedup_key or f'{notif_type}_{transfer_request.id}',
                include_admins=include_admins,
            )
    except Exception:
        pass


from core.permissions import matrix_permission                     # noqa: E402
from core.permissions import RouteModuleDeletePermission  # round 2, owner answers 2026-11-05

# Branch transfers = the `transfers` matrix module (Batch 4, Z-8c — was any logged-in user):
# reads need view; requesting and working a transfer need create / edit / approve / finalize;
# removing an item needs edit. The supply / request side checks and branch scoping below stay.
# PUT lots/ is the preparer's save, not an «edit» of someone else's request: a salesperson (create) and a
# supervisor (approve, no edit) prepare too, so it needs any of create / edit / approve (the view's
# approval.can_prepare role check stays the narrower gate). approve/, cancel-packed/ and resolve-write/ need only
# `view`: approval.approve_refusal / approver_refusal is the real gate (approver role flags, the
# group-11 «مدير صيدلية» of the sending branch — app role salesperson, owner D5 — and the two-person rule);
# granting the quality manager the `approve` matrix action would also open transits and the ERP-match tools.
# cancel/ keeps the old POST grants; a packed transfer is cancelled through its own cancel-packed/ action.
TRANSFERS = matrix_permission('transfers', post=('create', 'edit', 'approve', 'finalize'),
                              delete=('edit', 'delete'),
                              actions={'lots': ('create', 'edit', 'approve'),
                                       'approve': ('view',), 'cancel_packed': ('view',),
                                       'resolve_write': ('view',)})


class TransferRequestViewSet(viewsets.ModelViewSet):
    """
    CRUD + state machine for transfer requests.

    Standard CRUD:
        list, create, retrieve, partial_update, destroy

    State machine actions:
        submit          POST /{id}/submit/
        approve         POST /{id}/approve/
        reject          POST /{id}/reject/
        request_revision POST /{id}/revision/
        send_to_erp     POST /{id}/send-to-erp/
        complete        POST /{id}/complete/
        cancel          POST /{id}/cancel/

    Item management:
        add_item        POST  /{id}/items/
        remove_item     DELETE /{id}/items/{item_id}/

    Chatter:
        messages        GET/POST /{id}/messages/
    """

    permission_classes  = [IsAuthenticated, TRANSFERS, RouteModuleDeletePermission]
    pagination_class    = ListPagination   # the screen asks for 500 rows (?page_size=, max 500); NullsLastOrderingFilter ends in pk
    filter_backends     = [DjangoFilterBackend, WildcardSearchFilter, NullsLastOrderingFilter]
    filterset_fields    = ['status', 'requesting_branch', 'supplying_branch']
    search_fields       = [
        'request_number', 'notes',
        'items__item__name', 'items__item__softech_id',
    ]
    # Sortable list grid: *_sort annotations = the text the cell shows; status = lifecycle rank.
    ordering_fields     = ['created_at', 'updated_at', 'status', 'request_number', 'requesting_sort',
                           'supplying_sort', 'items_count', 'status_rank', 'created_by_sort', 'notes']
    ordering            = ['-created_at']

    def get_queryset(self):
        qs = TransferRequest.objects.select_related(
            'requesting_branch', 'supplying_branch',
            'created_by__user', 'reviewed_by__user',
        )
        # the list row only counts its lines, and items_count (annotated below) is that count
        # (TransferRequestListSerializer.total_items): the list prefetches nothing. Items, lots and chatter are the
        # detail's — at 500 rows they would be wasted queries of big sets.
        if self.action != 'list':
            qs = qs.prefetch_related(
                'items__item',
                'items__lots',
                'messages__created_by__user',
            )

        qs = _visible_transfers(qs, self.request.user).annotate(
            requesting_sort=branch_label('requesting_branch'),
            supplying_sort=branch_label('supplying_branch'),
            items_count=Count('items', distinct=True),
            status_rank=choice_rank('status', TransferRequest.STATUS_CHOICES),
            created_by_sort=staff_name_key('created_by'),
        )

        # Date range filters — wrap in try/except so malformed input returns
        # an empty queryset rather than a 500 from the DB driver
        date_from = self.request.query_params.get('date_from')
        date_to   = self.request.query_params.get('date_to')
        try:
            if date_from:
                qs = qs.filter(created_at__date__gte=date_from)
            if date_to:
                qs = qs.filter(created_at__date__lte=date_to)
        except Exception:
            pass  # silently ignore invalid date strings

        return qs

    def get_serializer_class(self):
        if self.action == 'list':
            return TransferRequestListSerializer
        if self.action == 'create':
            return TransferRequestCreateSerializer
        if self.action in ('update', 'partial_update'):
            return TransferRequestUpdateSerializer
        return TransferRequestDetailSerializer

    def perform_create(self, serializer):
        # a branch requests for itself; HQ may request on any branch's behalf
        branch_scope.check_branch_value(self.request.user, serializer, 'requesting_branch')
        profile = _profile(self.request)
        tr = serializer.save(created_by=profile)
        _system_log(tr, f'تم إنشاء الطلب بواسطة {profile.full_name}')

    def perform_update(self, serializer):
        # Batch 5: only the requesting side (or HQ) edits the request, and not onto a foreign branch
        from rest_framework.exceptions import PermissionDenied
        if not _can_request_side(_profile(self.request), serializer.instance):
            raise PermissionDenied('تعديل الطلب للفرع الطالب أو الإدارة فقط.')
        branch_scope.check_branch_value(self.request.user, serializer, 'requesting_branch')
        serializer.save()

    def perform_destroy(self, instance):
        from rest_framework.exceptions import PermissionDenied
        if not _can_request_side(_profile(self.request), instance):
            raise PermissionDenied('حذف الطلب للفرع الطالب أو الإدارة فقط.')
        if instance.status not in ('draft', 'cancelled'):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('لا يمكن حذف طلب تم تقديمه. استخدم الإلغاء بدلاً من ذلك.')
        instance.delete()

    # ── Submit ────────────────────────────────────────────────────────────────

    def _submit_refusal(self, profile, tr):
        """None when the request side may submit tr now, else (status, detail)."""
        if not _can_request_side(profile, tr):
            return status.HTTP_403_FORBIDDEN, 'فقط موظفو الفرع الطالب أو المشرفون يمكنهم تقديم الطلب'
        if not tr.can_submit:
            return status.HTTP_400_BAD_REQUEST, 'لا يمكن تقديم هذا الطلب — تأكد من إضافة أصناف وأن الحالة صحيحة'
        return None

    def _prepare_and_submit(self, profile, tr):
        """The ONE submit path (submit/ and create?submit=1): preparer role, then — in ONE locked
        transaction — stale lots re-checked, missing lots filled with nearest-expiry lots,
        prepared_by = the submitter and status pending. None, or (status, detail)."""
        if not approval.can_prepare(profile):
            return status.HTTP_403_FORBIDDEN, 'دورك لا يسمح بتجهيز التحويلات'
        from django.db import transaction
        try:
            with transaction.atomic():
                locked = TransferRequest.objects.select_for_update().get(pk=tr.pk)
                if not locked.can_submit:
                    return status.HTTP_400_BAD_REQUEST, 'لا يمكن تقديم هذا الطلب — تأكد من إضافة أصناف وأن الحالة صحيحة'
                replaced = workflow.fill_missing_lots(locked)
                if replaced:
                    if AuditLog.log('transfer_lots_saved', user=profile, obj=locked,
                                    old_data={'lots': {str(r['item_id']): r['before'] for r in replaced}},
                                    new_data={'lots': {str(r['item_id']): r['after'] for r in replaced}},
                                    note='أُعيد اقتراح التشغيلات عند التقديم') is None:
                        raise RuntimeError('audit write failed')   # never commit an unaudited change
                    _system_log(locked, 'أُعيد اقتراح التشغيلات عند التقديم للأصناف: '
                                + '، '.join(r['name'] for r in replaced))
                now = timezone.now()
                old_status = locked.status
                locked.prepared_by, locked.prepared_at = profile, now
                locked.status, locked.submitted_at = 'pending', now
                locked.save(update_fields=['prepared_by', 'prepared_at', 'status', 'submitted_at', 'updated_at'])
                approval.note_preparer(locked, profile)
                if AuditLog.log('transfer_submitted', user=profile, obj=locked,
                                old_data={'status': old_status}, new_data={'status': 'pending'},
                                note='تقديم تحويل بين الفروع') is None:
                    raise RuntimeError('audit write failed')   # never commit an unaudited change
        except workflow.WorkflowError as exc:
            return status.HTTP_400_BAD_REQUEST, str(exc)
        tr.refresh_from_db()
        _system_log(tr, f'تم تقديم الطلب بواسطة {profile.full_name}')
        return None

    def _announce_submitted(self, profile, tr):
        phone_alert_hooks.on_transfer_submitted(tr, profile)
        _notify(
            tr,
            f'طلب تحويل جديد — {tr.request_number}',
            f'فرع {tr.requesting_branch} يطلب تحويل {tr.items.count()} صنف. يرجى المراجعة.',
            'transfer_request',
        )

    def create(self, request, *args, **kwargs):
        """POST /transfers/ — ?submit=1 saves AND submits in one transaction (full audit FE-11).

        Before, the screen called create then submit: a refused or failed submit left a draft behind,
        and pressing save again made a second request. Now a refused submit saves nothing.
        """
        if request.query_params.get('submit') not in ('1', 'true'):
            return super().create(request, *args, **kwargs)
        from django.db import transaction
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = _profile(request)
        with transaction.atomic():
            self.perform_create(serializer)
            tr = serializer.instance
            refusal = self._submit_refusal(profile, tr) or self._prepare_and_submit(profile, tr)
            if refusal:
                transaction.set_rollback(True)
        if refusal:
            code, detail = refusal
            return Response({'detail': detail}, status=code)
        self._announce_submitted(profile, tr)
        tr.refresh_from_db()
        return Response(TransferRequestDetailSerializer(tr, context={'request': request}).data,
                        status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        refusal = self._submit_refusal(profile, tr)
        if refusal:
            code, detail = refusal
            return Response({'detail': detail}, status=code)

        refusal = self._prepare_and_submit(profile, tr)
        if refusal:
            code, detail = refusal
            return Response({'detail': detail}, status=code)
        self._announce_submitted(profile, tr)

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Prepare (lots) ────────────────────────────────────────────────────────

    @action(detail=True, methods=['get'], url_path='prepare')
    def prepare(self, request, pk=None):
        """GET /transfers/{id}/prepare/ — live stock, lots (saved or nearest-expiry suggestion) per line."""
        return Response(stock_view.transfer_view(self.get_object()))

    @action(detail=True, methods=['put'], url_path='lots')
    def lots(self, request, pk=None):
        """PUT /transfers/{id}/lots/ — save the lots of the lines sent (preparer, editable request)."""
        tr = self.get_object()
        profile = _profile(request)
        if not approval.can_prepare(profile):
            return Response({'detail': 'دورك لا يسمح بتجهيز التحويلات'}, status=status.HTTP_403_FORBIDDEN)
        if not tr.is_editable:
            return Response({'detail': 'لا يمكن تعديل التشغيلات في الحالة الحالية'},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = LotsBodySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from django.db import transaction
        try:
            with transaction.atomic():
                locked = TransferRequest.objects.select_for_update().get(pk=tr.pk)
                if not locked.is_editable:
                    raise workflow.WorkflowError('لا يمكن تعديل التشغيلات في الحالة الحالية')
                before, after = workflow.save_lots(locked, serializer.validated_data['lines'])
                approval.note_preparer(locked, profile)
                AuditLog.log('transfer_lots_saved', user=profile, obj=locked, old_data={'lots': before},
                             new_data={'lots': after}, note='حفظ تشغيلات التحويل', request=request)
                _system_log(locked, f'تم تعديل تشغيلات {len(after)} صنف بواسطة {profile.full_name}')
        except workflow.WorkflowError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'lines': [{'item_id': int(i), 'lots': lots} for i, lots in after.items()]})

    # ── Approve ───────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve with the route. Two people: the approver is never the preparer, and only an approver
        role or the group-11 manager of the SENDING branch may approve (approval.approve_refusal)."""
        tr = self.get_object()
        profile = _profile(request)

        refusal = approval.approve_refusal(request.user, tr)
        if refusal:
            return Response({'detail': refusal}, status=status.HTTP_403_FORBIDDEN)
        if not tr.can_approve:
            return Response(
                {'detail': 'هذا الطلب لا يمكن اعتماده في حالته الحالية'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vehicle = serializer.validated_data['vehicle']
        if vehicle not in ('manual', 'direct'):
            return Response({'detail': 'غير متاح بعد — يأتي في المرحلة التالية'},
                            status=status.HTTP_400_BAD_REQUEST)
        if vehicle == 'direct':
            from apps.branches.models import HQNotConfigured
            from . import writer
            try:
                why = writer.direct_refusal(tr, profile)
            except HQNotConfigured:
                why = writer.REFUSE_HQ
            if why:
                return Response({'detail': why}, status=status.HTTP_400_BAD_REQUEST)
        items_data = {
            i['item_id']: i['approved_quantity']
            for i in serializer.validated_data.get('items', [])
        }

        from django.db import transaction
        try:
            with transaction.atomic():
                tr = TransferRequest.objects.select_for_update().get(pk=tr.pk)
                if not tr.can_approve:
                    raise workflow.WorkflowError('هذا الطلب لا يمكن اعتماده في حالته الحالية')
                lines = list(tr.items.select_related('item'))
                if set(items_data) - {ln.item_id for ln in lines}:
                    raise workflow.WorkflowError('صنف غير موجود في الطلب')
                if {ln.item_id for ln in lines} - set(items_data):
                    raise workflow.WorkflowError('يجب تأكيد كل الأصناف')
                for ln in lines:
                    if items_data[ln.item_id] > ln.quantity:
                        raise workflow.WorkflowError(
                            f'الكمية المعتمدة لـ«{ln.item.name}» ({items_data[ln.item_id]}) '
                            f'أكبر من المطلوبة ({ln.quantity})')
                wanted = {ln.item_id: items_data[ln.item_id] for ln in lines}
                workflow.check_live_stock(tr, wanted)

                before = {'status': tr.status, 'vehicle': tr.vehicle,
                          'approved': {str(ln.item_id): str(ln.approved_quantity) for ln in lines}}
                tr.status = 'approved'
                tr.vehicle = vehicle
                tr.reviewed_by = profile
                tr.reviewed_at = timezone.now()
                tr.save(update_fields=['status', 'vehicle', 'reviewed_by', 'reviewed_at', 'updated_at'])
                for line in lines:
                    line.approved_quantity = items_data[line.item_id]
                    line.save(update_fields=['approved_quantity'])
                after = {'status': tr.status, 'vehicle': tr.vehicle,
                         'approved': {str(ln.item_id): str(ln.approved_quantity) for ln in lines}}
                AuditLog.log('transfer_approved', user=profile, obj=tr, old_data=before, new_data=after,
                             note='اعتماد تحويل بين الفروع (مباشر)' if vehicle == 'direct' else 'اعتماد تحويل بين الفروع (يدوي)', request=request)
        except workflow.WorkflowError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        _system_log(tr, f'تم اعتماد الطلب بواسطة {profile.full_name}')
        phone_alert_hooks.on_transfer_status(tr, profile)
        _notify(
            tr,
            f'تم اعتماد طلبك — {tr.request_number}',
            'تمت الموافقة على طلب التحويل وهو الآن قيد التجهيز.',
            'transfer_response',
            branch=tr.requesting_branch,  # notify the requesting branch, not the supplying one
        )

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Pack ──────────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='pack')
    def pack(self, request, pk=None):
        """Pack an approved transfer: quantities may only go DOWN. All zero closes the request."""
        tr = self.get_object()
        profile = _profile(request)
        if not approval.may_pack(profile, tr):
            return Response({'detail': 'التجهيز للفرع المصدر أو الإدارة فقط'},
                            status=status.HTTP_403_FORBIDDEN)
        if not tr.can_pack:
            return Response({'detail': 'لا يمكن تجهيز هذا الطلب في حالته الحالية'},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = PackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        packed_in = {ln['item_id']: ln['packed_quantity'] for ln in serializer.validated_data['lines']}

        from django.db import transaction
        try:
            with transaction.atomic():
                tr = TransferRequest.objects.select_for_update().get(pk=tr.pk)
                if not tr.can_pack:
                    raise workflow.WorkflowError('لا يمكن تجهيز هذا الطلب في حالته الحالية')
                lines = list(tr.items.select_related('item'))
                if set(packed_in) - {ln.item_id for ln in lines}:
                    raise workflow.WorkflowError('صنف غير موجود في الطلب')
                if {ln.item_id for ln in lines} - set(packed_in):
                    raise workflow.WorkflowError('يجب تأكيد كل الأصناف')
                before, after, final = {}, {}, {}
                for ln in lines:
                    approved = ln.approved_quantity if ln.approved_quantity is not None else ln.quantity
                    qty = packed_in[ln.item_id]
                    if qty > approved or qty < 0:
                        raise workflow.WorkflowError(
                            f'لا يمكن زيادة الكمية عند التجهيز («{ln.item.name}»: المعتمد {approved})')
                    final[ln.item_id] = qty
                    before[str(ln.item_id)] = {'approved': str(approved), 'lots': workflow.lot_snapshot(ln)}
                for ln in lines:
                    ln.packed_quantity = final[ln.item_id]        # what leaves the branch; approved stays
                    ln.save(update_fields=['packed_quantity'])
                    workflow.scale_lots(ln, final[ln.item_id])
                    after[str(ln.item_id)] = {'packed': str(final[ln.item_id]),
                                              'lots': workflow.lot_snapshot(ln)}
                old_status = tr.status
                tr.packed_by = profile
                tr.packed_at = timezone.now()
                update = ['packed_by', 'packed_at', 'status', 'updated_at']
                if all(q == 0 for q in final.values()):
                    tr.status = 'cancelled'
                    tr.notes = ((tr.notes + '\n') if tr.notes else '') + 'لم يُرسل شيء — أُغلق عند التجهيز'
                    update.append('notes')
                else:
                    tr.status = 'packed'
                tr.save(update_fields=update)
                AuditLog.log('transfer_packed', user=profile, obj=tr,
                             old_data={'status': old_status, 'lines': before},
                             new_data={'status': tr.status, 'lines': after},
                             note='تجهيز تحويل بين الفروع', request=request)
        except workflow.WorkflowError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        _system_log(tr, f'تم تجهيز الطلب بواسطة {profile.full_name}' if tr.status == 'packed'
                    else f'أُغلق الطلب عند التجهيز بواسطة {profile.full_name} — لم يُرسل شيء')
        phone_alert_hooks.on_transfer_status(tr, profile)
        write = None
        if tr.status == 'packed' and tr.vehicle == 'direct':
            from . import writer
            try:
                outcome = writer.write_transfer(tr, profile, request)    # outside any atomic block
                tr, write = outcome.transfer, _write_payload(outcome)
            except HQNotConfigured:                                      # R9: pack succeeded, HTTP stays 200
                write = _hq_blocked_payload()
        return Response(self._detail_with_write(request, tr, write))

    @staticmethod
    def _detail_with_write(request, tr, write):
        data = dict(TransferRequestDetailSerializer(tr, context={'request': request}).data)
        data['write'] = write
        return data

    # ── S2: preview / retry / resolve the direct doc-125 write ────────────────

    @action(detail=True, methods=['get'], url_path='preview-125')
    def preview_125(self, request, pk=None):
        """GET /transfers/{id}/preview-125/ - the 125 rows that would be written (read only)."""
        from . import writer
        tr = self.get_object()          # the queryset scope is the view permission
        if tr.status not in ('approved', 'packed', 'writing', 'write_failed'):
            return Response({'detail': 'لا توجد معاينة لهذه الحالة'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(writer.preview(tr, request.user))
        except writer.SenderUnreachable:
            return Response({'detail': writer.MSG_UNREACHABLE}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    @action(detail=True, methods=['post'], url_path='retry-write')
    def retry_write(self, request, pk=None):
        """POST /transfers/{id}/retry-write/ - «تحقق وأعد المحاولة»: lookup first, then write (writer owns it)."""
        from . import writer
        tr = self.get_object()
        profile = _profile(request)
        if not approval.may_pack(profile, tr):
            return Response({'detail': 'التجهيز للفرع المصدر أو الإدارة فقط'},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            outcome = writer.write_transfer(tr, profile, request)
        except HQNotConfigured:
            payload = _hq_blocked_payload()
            data = self._detail_with_write(request, tr, payload)
            data['detail'] = payload['detail']
            return Response(data, status=status.HTTP_400_BAD_REQUEST)
        payload = _write_payload(outcome)
        data = self._detail_with_write(request, outcome.transfer, payload)
        if outcome.kind == 'blocked':
            data['detail'] = outcome.detail
            return Response(data, status=status.HTTP_400_BAD_REQUEST)
        return Response(data)

    @action(detail=True, methods=['post'], url_path='resolve-write')
    def resolve_write(self, request, pk=None):
        """POST /transfers/{id}/resolve-write/ {action: manual|cancel, reason} - the approver's way out of a
        direct write that cannot go on (writer.resolve_case):
          stuck   (write_failed / stale writing): looks the stamped 125 up first (adopts it if it exists); only
                  then switches the transfer to the manual route (→ packed) or cancels it;
          packed  (packed + direct, switch off / gate refuses): never claimed (R16) → no lookup; manual / cancel;
          refused (approved + direct after a refused write, R15): no lookup; manual only — vehicle → manual,
                  status stays approved, the lots chosen at pack time are not touched."""
        from . import writer
        tr = self.get_object()
        profile = _profile(request)
        refusal = approval.approver_refusal(request.user, tr)
        if refusal:
            return Response({'detail': refusal}, status=status.HTTP_403_FORBIDDEN)
        act = str((request.data or {}).get('action') or '').strip()
        reason = str((request.data or {}).get('reason') or '').strip()
        if act not in ('manual', 'cancel'):
            return Response({'detail': 'الإجراء غير صالح'}, status=status.HTTP_400_BAD_REQUEST)
        if len(reason) < 5:
            return Response({'detail': 'اكتب السبب (٥ أحرف على الأقل)'}, status=status.HTTP_400_BAD_REQUEST)
        not_now = 'لا يمكن تنفيذ هذا الإجراء في حالته الحالية'
        case = writer.resolve_case(tr)
        if not case or (case == writer.RESOLVE_REFUSED and act != 'manual'):
            return Response({'detail': not_now}, status=status.HTTP_400_BAD_REQUEST)
        outcome = None
        if case == writer.RESOLVE_STUCK:       # a batch may have been sent: adopt the stamped 125 if it exists
            try:
                outcome = writer.adopt_or_none(tr, profile, request)
            except writer.SenderUnreachable:
                return Response({'detail': writer.MSG_UNREACHABLE}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            except HQNotConfigured:
                payload = _hq_blocked_payload()
                return Response({'detail': payload['detail'], 'write': payload},
                                status=status.HTTP_400_BAD_REQUEST)
        if outcome is not None:
            payload = _write_payload(outcome)
            data = self._detail_with_write(request, outcome.transfer, payload)
            if outcome.kind in ('blocked', 'failed'):
                data['detail'] = outcome.detail
                return Response(data, status=status.HTTP_400_BAD_REQUEST)
            return Response(data)

        def apply(t):
            before = {'status': t.status, 'vehicle': t.vehicle, 'write_error': t.write_error}
            if act == 'manual':
                # refused case: stays approved (re-pack on the manual route); otherwise the lots are packed
                new_status = 'approved' if t.status == 'approved' else 'packed'
                t.vehicle, t.status, t.write_error = 'manual', new_status, ''
                return (['vehicle', 'status', 'write_error'], before,
                        {'status': new_status, 'vehicle': 'manual', 'reason': reason})
            t.status = 'cancelled'
            return ['status'], before, {'status': 'cancelled', 'reason': reason}

        def still(t):                          # the locked row must still be in the SAME case
            return writer.resolve_case(t) == case

        try:
            tr = transition(tr, allowed=still, refusal=not_now,
                            action='transfer_write_to_manual' if act == 'manual' else 'transfer_cancelled',
                            profile=profile, request=request, apply=apply, note=reason)
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)
        if act == 'manual':
            detail = 'حُوّل الطلب إلى الإدخال اليدوي'
            _system_log(tr, f'{detail} بواسطة {profile.full_name} — السبب: {reason}')
        else:
            detail = 'تم إلغاء الطلب'
            _system_log(tr, f'تم إلغاء الطلب بواسطة {profile.full_name} بعد تعذّر الإدخال المباشر — السبب: {reason}')
            phone_alert_hooks.on_transfer_status(tr, profile)
        return Response(self._detail_with_write(
            request, tr, {'kind': 'manual' if act == 'manual' else 'cancelled', 'docnumber': None,
                          'detail': detail}))

    # ── Reject ────────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        if not _can_supply_side(profile, tr):
            return Response(
                {'detail': 'فقط موظفو الفرع المصدر أو المشرفون يمكنهم رفض الطلب'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = RejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data['rejection_reason']

        def apply(t):
            before = {'status': t.status}
            t.status = 'rejected'
            t.reviewed_by = profile
            t.reviewed_at = timezone.now()
            t.rejection_reason = reason
            return (['status', 'reviewed_by', 'reviewed_at', 'rejection_reason'], before,
                    {'status': 'rejected', 'rejection_reason': reason})

        try:
            tr = transition(tr, allowed=lambda t: t.can_reject,
                            refusal='هذا الطلب لا يمكن رفضه في حالته الحالية',
                            action='transfer_rejected', profile=profile, request=request,
                            apply=apply, note='رفض تحويل بين الفروع')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)

        _system_log(tr, f'تم رفض الطلب بواسطة {profile.full_name}. السبب: {tr.rejection_reason}')
        phone_alert_hooks.on_transfer_status(tr, profile)
        _notify(
            tr,
            f'تم رفض طلبك — {tr.request_number}',
            f'سبب الرفض: {tr.rejection_reason}',
            'transfer_response',
            branch=tr.requesting_branch,  # notify the requesting branch, not the supplying one
        )

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Request Revision ──────────────────────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='revision')
    def request_revision(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        if not _can_supply_side(profile, tr):
            return Response(
                {'detail': 'فقط موظفو الفرع المصدر أو المشرفون يمكنهم طلب التعديل'},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = RevisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        notes = serializer.validated_data['revision_notes']

        def apply(t):
            before = {'status': t.status, 'preparer_ids': t.preparer_ids}
            t.status = 'needs_revision'
            t.reviewed_by = profile
            t.reviewed_at = timezone.now()
            t.revision_notes = notes
            t.preparer_ids = []       # a new prepare cycle starts (two-person rule counts this cycle only)
            return (['status', 'reviewed_by', 'reviewed_at', 'revision_notes', 'preparer_ids'], before,
                    {'status': 'needs_revision', 'preparer_ids': [], 'revision_notes': notes})

        try:
            tr = transition(tr, allowed=lambda t: t.can_request_revision,
                            refusal='لا يمكن طلب التعديل في الحالة الحالية',
                            action='transfer_revision_requested', profile=profile, request=request,
                            apply=apply, note='طلب تعديل تحويل بين الفروع')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)

        _system_log(tr, f'طُلب التعديل بواسطة {profile.full_name}: {tr.revision_notes}')
        phone_alert_hooks.on_transfer_status(tr, profile)
        _notify(
            tr,
            f'يحتاج طلبك تعديلاً — {tr.request_number}',
            tr.revision_notes,
            'transfer_response',
            branch=tr.requesting_branch,  # notify the requesting branch to make changes
        )

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Send to ERP ───────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='send-to-erp')
    def send_to_erp(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        if not _can_supply_side(profile, tr):
            return Response(
                {'detail': 'فقط موظفو الفرع المصدر أو المشرفون يمكنهم الإرسال للـ ERP'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = SendToERPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        erp_ref = serializer.validated_data.get('erp_reference', '').strip()

        def apply(t):
            before = {'status': t.status, 'erp_reference': t.erp_reference}
            t.status = 'sent_to_erp'
            t.sent_to_erp_at = timezone.now()
            t.sent_to_erp_by = profile
            t.erp_reference = erp_ref
            update_fields = ['status', 'sent_to_erp_at', 'sent_to_erp_by', 'erp_reference']
            # If a doc number was provided, queue ERP match verification immediately
            if erp_ref:
                t.erp_match_status   = 'pending'
                t.erp_check_attempts = 0
                update_fields += ['erp_match_status', 'erp_check_attempts']
            return update_fields, before, {'status': 'sent_to_erp', 'erp_reference': erp_ref}

        try:
            tr = transition(tr, allowed=lambda t: t.can_send_to_erp,
                            refusal='يجب اعتماد الطلب أولاً قبل الإرسال للـ ERP',
                            action='transfer_sent_to_erp', profile=profile, request=request,
                            apply=apply, note='إرسال تحويل للـ ERP')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)
        phone_alert_hooks.on_transfer_status(tr, profile)

        ref_label = f' (مرجع: {erp_ref})' if erp_ref else ''
        _system_log(
            tr,
            f'تم الإرسال للـ ERP بواسطة {profile.full_name}{ref_label}'
        )
        if erp_ref:
            _system_log(tr, f'🔍 جارٍ التحقق من المستند {erp_ref} في SOFTECH — قد يستغرق ذلك عدة ساعات حتى يتم استلام البيانات من الفرع المصدر.')

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Check ERP Match (manual trigger) ─────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='check-erp-match')
    def check_erp_match(self, request, pk=None):
        """
        POST /{id}/check-erp-match/
        Admin / purchasing only — manually trigger ERP match verification.
        Runs ERPMatcher, persists result, logs to chatter, returns updated serializer.
        """
        tr = self.get_object()
        profile = _profile(request)

        if not profile or profile.role not in ('admin', 'purchasing'):
            return Response(
                {'detail': 'هذا الإجراء مخصص للمشرفين ومسؤولي المشتريات فقط'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if tr.status not in ('sent_to_erp', 'completed'):
            return Response(
                {'detail': 'يمكن التحقق من المطابقة فقط للطلبات المُرسَلة إلى ERP'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Rate limit: max one check per 20 seconds to protect the Sybase connection
        if tr.erp_last_checked:
            elapsed = (timezone.now() - tr.erp_last_checked).total_seconds()
            if elapsed < 20:
                remaining = int(20 - elapsed) + 1
                return Response(
                    {'detail': f'يرجى الانتظار {remaining} ثانية قبل إعادة الفحص.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )

        from .erp_matcher import ERPMatcher, apply_match_result, ERP_MATCH_UPDATE_FIELDS

        result = ERPMatcher(tr).run()
        apply_match_result(tr, result)

        # If auto-search discovered the docnumber, persist it to erp_reference
        update_fields = list(ERP_MATCH_UPDATE_FIELDS)
        if result.get('discovered_doc') and not tr.erp_reference:
            tr.erp_reference = result['discovered_doc']
            if 'erp_reference' not in update_fields:
                update_fields.append('erp_reference')

        tr.save(update_fields=update_fields)

        # Log result to chatter
        _system_log(tr, result['detail'])

        # Notify both branches if matched
        if result['status'] in ('matched', 'partial'):
            _notify(
                tr,
                f'تم التحقق من مستند ERP — {tr.request_number}',
                result['detail'],
                'transfer_response',
                branch=tr.requesting_branch,
            )

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Dispatch (delivery tracking) ──────────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='record-dispatch', url_name='record_dispatch')
    def record_dispatch(self, request, pk=None):
        """POST /{id}/record-dispatch/ — record dispatch with delivery person."""
        tr = self.get_object()
        profile = _profile(request)

        dispatch_refusal = 'لا يمكن تسجيل الإرسال في الحالة الحالية أو تم الإرسال مسبقاً'
        if not tr.can_dispatch:
            return Response({'detail': dispatch_refusal}, status=status.HTTP_400_BAD_REQUEST)

        delivery_person = request.data.get('delivery_person_name', '').strip()
        if not delivery_person:
            return Response(
                {'detail': 'اسم مندوب التوصيل مطلوب'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        def apply(t):
            before = {'dispatched_at': None, 'delivery_person_name': t.delivery_person_name}
            t.delivery_person_name = delivery_person
            t.dispatched_at = timezone.now()
            t.dispatched_by = profile
            return (['delivery_person_name', 'dispatched_at', 'dispatched_by'], before,
                    {'dispatched_at': t.dispatched_at.isoformat(), 'delivery_person_name': delivery_person})

        try:
            tr = transition(tr, allowed=lambda t: t.can_dispatch, refusal=dispatch_refusal,
                            action='transfer_dispatched', profile=profile, request=request,
                            apply=apply, note='تسجيل إرسال تحويل')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)

        _system_log(
            tr,
            f'تم الإرسال بواسطة {profile.full_name} — المندوب: {delivery_person}'
        )

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Complete ──────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        if not _can_request_side(profile, tr):
            return Response(
                {'detail': 'فقط موظفو الفرع الطالب أو المشرفون يمكنهم تأكيد الاستلام وإغلاق الطلب'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CompleteWithReceiptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items_data = {
            i['item_id']: i['received_quantity']
            for i in serializer.validated_data.get('items', [])
        }

        def apply(t):
            before = {'status': t.status}
            t.status = 'completed'
            t.completed_at = timezone.now()
            received = {}
            # Persist per-item received quantities when supplied (same transaction as the status)
            if items_data:
                for line in t.items.all():
                    if line.item_id in items_data:
                        line.received_quantity = items_data[line.item_id]
                        line.save(update_fields=['received_quantity'])
                        received[str(line.item_id)] = str(line.received_quantity)
            return ['status', 'completed_at'], before, {'status': 'completed', 'received': received}

        try:
            tr = transition(tr, allowed=lambda t: t.status == 'sent_to_erp',
                            refusal='يجب إرسال الطلب للـ ERP أولاً',
                            action='transfer_completed', profile=profile, request=request,
                            apply=apply, note='استلام وإغلاق تحويل')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)

        _system_log(tr, f'تم إغلاق الطلب كمكتمل بواسطة {profile.full_name}')
        phone_alert_hooks.on_transfer_status(tr, profile)

        return Response(
            TransferRequestDetailSerializer(tr, context={'request': request}).data
        )

    # ── Cancel ────────────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        tr = self.get_object()
        profile = _profile(request)

        if tr.status == 'writing':
            return Response({'detail': 'جارٍ الإدخال — تحقق أولاً'}, status=status.HTTP_400_BAD_REQUEST)
        if tr.status == 'packed':
            return self._cancel_packed(request, tr, profile)
        if not _can_request_side(profile, tr):
            return Response(
                {'detail': 'فقط موظفو الفرع الطالب أو المشرفون يمكنهم إلغاء الطلب'},
                status=status.HTTP_403_FORBIDDEN,
            )

        def apply(t):
            before = {'status': t.status}
            t.status = 'cancelled'
            return ['status'], before, {'status': 'cancelled'}

        try:
            tr = transition(tr, allowed=lambda t: t.can_cancel and t.status != 'packed',
                            refusal='لا يمكن إلغاء هذا الطلب في حالته الحالية',
                            action='transfer_cancelled', profile=profile, request=request,
                            apply=apply, note='إلغاء تحويل بين الفروع')
        except TransitionRefused as e:
            return Response({'detail': e.detail}, status=e.status_code)

        _system_log(tr, f'تم إلغاء الطلب بواسطة {profile.full_name}')
        phone_alert_hooks.on_transfer_status(tr, profile)

        return Response({'detail': 'تم إلغاء الطلب'})

    @action(detail=True, methods=['post'], url_path='cancel-packed')
    def cancel_packed(self, request, pk=None):
        """POST /transfers/{id}/cancel-packed/ {reason} - an approver cancels a PACKED transfer (owner M5)."""
        tr = self.get_object()
        if tr.status != 'packed':
            return Response({'detail': 'لا يمكن إلغاء هذا الطلب في حالته الحالية'},
                            status=status.HTTP_400_BAD_REQUEST)
        return self._cancel_packed(request, tr, _profile(request))

    def _cancel_packed(self, request, tr, profile):
        """A packed transfer is cancelled by an approver (approval.approver_refusal; the two-person rule does
        not apply) with a required reason; audited before -> after and logged in the chatter."""
        refusal = approval.approver_refusal(request.user, tr)
        if refusal:
            return Response({'detail': refusal}, status=status.HTTP_403_FORBIDDEN)
        reason = str((request.data or {}).get('reason') or '').strip()
        if not reason:
            return Response({'detail': 'سبب الإلغاء مطلوب'}, status=status.HTTP_400_BAD_REQUEST)
        from django.db import transaction
        with transaction.atomic():
            locked = TransferRequest.objects.select_for_update().get(pk=tr.pk)
            if locked.status != 'packed':
                return Response({'detail': 'لا يمكن إلغاء هذا الطلب في حالته الحالية'},
                                status=status.HTTP_400_BAD_REQUEST)
            old_status = locked.status
            locked.status = 'cancelled'
            locked.notes = ((locked.notes + '\n') if locked.notes else '') + f'أُلغي بعد التجهيز: {reason}'
            locked.save(update_fields=['status', 'notes', 'updated_at'])
            AuditLog.log('transfer_cancelled', user=profile, obj=locked,
                         old_data={'status': old_status}, new_data={'status': 'cancelled', 'reason': reason},
                         note='إلغاء تحويل مجهّز', request=request)
        _system_log(locked, f'تم إلغاء الطلب بعد التجهيز بواسطة {profile.full_name} — السبب: {reason}')
        phone_alert_hooks.on_transfer_status(locked, profile)
        return Response({'detail': 'تم إلغاء الطلب'})

    # ── Item management ───────────────────────────────────────────────────────

    @action(detail=True, methods=['post', 'get'], url_path='items')
    def items(self, request, pk=None):
        tr = self.get_object()

        if request.method == 'GET':
            from .serializers import TransferRequestItemSerializer
            return Response(
                TransferRequestItemSerializer(tr.items.all(), many=True).data
            )

        # POST — add item
        if not tr.is_editable:
            return Response(
                {'detail': 'لا يمكن تعديل الأصناف في حالة الطلب الحالية'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = TransferRequestItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item_obj = serializer.validated_data['item']

        if tr.items.filter(item=item_obj).exists():
            return Response(
                {'detail': f'الصنف "{item_obj.name}" موجود بالفعل في الطلب'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        line = TransferRequestItem.objects.create(request=tr, **serializer.validated_data)
        from .serializers import TransferRequestItemSerializer
        return Response(
            TransferRequestItemSerializer(line).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['delete', 'patch'], url_path=r'items/(?P<item_id>[0-9]+)')
    def item_detail(self, request, pk=None, item_id=None):
        tr = self.get_object()

        if not tr.is_editable:
            return Response(
                {'detail': 'لا يمكن تعديل الأصناف في حالة الطلب الحالية'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            line = tr.items.get(pk=item_id)
        except TransferRequestItem.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        if request.method == 'DELETE':
            line.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)

        # PATCH — update qty/notes
        serializer = TransferRequestItemWriteSerializer(
            line, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        from .serializers import TransferRequestItemSerializer
        return Response(TransferRequestItemSerializer(line).data)

    # ── Chatter / Messages (text / image / voice) ─────────────────────────────

    @action(
        detail=True, methods=['get', 'post'], url_path='messages',
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def messages(self, request, pk=None):
        tr = self.get_object()

        if request.method == 'GET':
            msgs = tr.messages.select_related('created_by__user').order_by('created_at')
            return Response(
                TransferRequestMessageSerializer(msgs, many=True, context={'request': request}).data
            )

        # POST — text, image, or voice note
        profile = _profile(request)
        serializer = TransferRequestMessageCreateSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)

        msg = TransferRequestMessage.objects.create(
            request=tr,
            created_by=profile,
            **serializer.validated_data,
        )

        # Notify the OTHER side that a message arrived
        # (system log entries never trigger notifications)
        if msg.message_type != 'system' and profile:
            snippet = (msg.message or '📎 مرفق')[:60]
            sender_name = profile.full_name
            if profile.branch_id == tr.requesting_branch_id:
                # Sender is requesting branch → notify supplying branch
                _notify(
                    tr,
                    f'رسالة جديدة — {tr.request_number}',
                    f'{sender_name}: {snippet}',
                    'transfer_request',
                    branch=tr.supplying_branch,
                )
            elif profile.branch_id == tr.supplying_branch_id:
                # Sender is supplying branch → notify requesting branch
                _notify(
                    tr,
                    f'رسالة جديدة — {tr.request_number}',
                    f'{sender_name}: {snippet}',
                    'transfer_response',
                    branch=tr.requesting_branch,
                )
            # HQ/admin senders → no cross-branch notification to avoid noise

        return Response(
            TransferRequestMessageSerializer(msg, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    # ── Chatter: delete a message (soft-delete) ──────────────────────────────

    @action(
        detail=True, methods=['delete'],
        url_path=r'messages/(?P<message_id>[0-9]+)',
        url_name='delete_message',
    )
    def delete_message(self, request, pk=None, message_id=None):
        """
        DELETE /api/transfers/{id}/messages/{message_id}/

        Soft-deletes a message. Only the author or an admin may delete.
        System messages (status logs) cannot be deleted.
        """
        tr = self.get_object()
        profile = _profile(request)

        try:
            msg = tr.messages.get(pk=message_id)
        except TransferRequestMessage.DoesNotExist:
            return Response({'detail': 'الرسالة غير موجودة'}, status=status.HTTP_404_NOT_FOUND)

        if msg.is_deleted:
            return Response({'detail': 'هذه الرسالة محذوفة مسبقاً'}, status=status.HTTP_400_BAD_REQUEST)

        if msg.message_type == 'system':
            return Response({'detail': 'لا يمكن حذف رسائل النظام'}, status=status.HTTP_403_FORBIDDEN)

        is_author = (msg.created_by_id and profile and msg.created_by_id == profile.id)
        is_admin  = (profile and profile.role == 'admin')
        if not is_author and not is_admin:
            return Response(
                {'detail': 'لا يمكنك حذف رسائل الآخرين'},
                status=status.HTTP_403_FORBIDDEN,
            )

        msg.is_deleted = True
        msg.deleted_at  = timezone.now()
        msg.deleted_by  = profile
        msg.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by'])

        return Response(
            TransferRequestMessageSerializer(msg, context={'request': request}).data
        )

    # ── SOFTECH stktrans reference validation ─────────────────────────────────

    @action(detail=True, methods=['post'], url_path='validate-erp-ref')
    def validate_erp_ref(self, request, pk=None):
        """
        POST /{id}/validate-erp-ref/
        Body: {"doc_number": "...", "branch_code": "..."}
        Looks up the doc_number in SOFTECH stktransm to confirm it exists.
        Returns the transaction details if found, 404 if not.
        """
        doc_number = (request.data.get('doc_number') or '').strip()
        branch_code = (request.data.get('branch_code') or '').strip()

        if not doc_number or not branch_code:
            return Response(
                {'detail': 'doc_number و branch_code مطلوبان'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from config.sybase import get_sybase_connection
            from apps.sync.sybase_queries import QUERY_VALIDATE_STKTRANS
            conn = get_sybase_connection(interactive=True)
            cursor = conn.cursor()
            cursor.execute(QUERY_VALIDATE_STKTRANS, [doc_number, branch_code])
            row = cursor.fetchone()
            conn.close()
        except Exception as e:
            return Response(
                {'detail': f'خطأ في الاتصال بـ SOFTECH: {public_error(request, e)}'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if not row:
            return Response(
                {'valid': False, 'detail': 'رقم المستند غير موجود في النظام لهذا الفرع'},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response({
            'valid': True,
            'doc_number': row[0],
            'doc_code': row[1],
            'branch_code': row[2],
            'doc_date': str(row[3]) if row[3] else None,
            'doc_value': float(row[4]) if row[4] else None,
            'user_code': row[5],
        })

    # ── Stock lookup (for UI) ─────────────────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='item_stock')
    def item_stock(self, request):
        """
        GET /api/transfers/item_stock/?item_id=123
        Returns stock at ALL branches for one item.
        """
        item_id = request.query_params.get('item_id')
        if not item_id:
            return Response({'detail': 'item_id مطلوب'}, status=status.HTTP_400_BAD_REQUEST)

        from apps.catalog.models import Item, ItemStock
        from apps.reservations.models import Reservation
        from django.db.models import Count, Q

        try:
            item = Item.objects.get(pk=item_id)
        except Item.DoesNotExist:
            return Response({'detail': 'الصنف غير موجود'}, status=status.HTTP_404_NOT_FOUND)

        stocks = ItemStock.objects.filter(item=item).select_related('branch')
        res_counts = (
            Reservation.objects
            .filter(item=item, status__in=['pending', 'available', 'contacted', 'confirmed'])
            .values('branch_id')
            .annotate(count=Count('id'))
        )
        res_map = {r['branch_id']: r['count'] for r in res_counts}

        return Response({
            'item': {
                'id': item.id,
                'name': item.name,
                'softech_id': item.softech_id,
                'name_scientific': item.name_scientific,
            },
            'stock_by_branch': [
                {
                    'branch_id':          s.branch.id,
                    'branch_name':        s.branch.name_ar or s.branch.name,
                    'quantity_on_hand':   float(s.quantity_on_hand),
                    'monthly_qty':        float(s.monthly_qty),
                    'active_reservations': res_map.get(s.branch_id, 0),
                }
                for s in stocks
            ],
        })

    # ── Print Receipt ─────────────────────────────────────────────────────────

    @action(detail=True, methods=['get'], url_path='print')
    def print_receipt(self, request, pk=None):
        """
        GET /api/transfers/{id}/print/

        Returns a clean data payload for printable receipt rendering.
        Logs the print action to the chatter.
        """
        tr      = self.get_object()
        profile = _profile(request)

        # Only log the print event when the caller explicitly opts in (prevents
        # chatter spam from automatic print previews / pre-renders)
        if request.query_params.get('log') == '1':
            _system_log(tr, f'تم طباعة الطلب بواسطة {profile.full_name if profile else "النظام"}')

        items_data = [
            {
                'item_code':         line.item.softech_id,
                'item_name':         line.item.name,
                'item_scientific':   line.item.name_scientific,
                'quantity':          float(line.quantity),
                'approved_quantity': float(line.approved_quantity) if line.approved_quantity is not None else None,
                'packed_quantity':   float(line.packed_quantity) if line.packed_quantity is not None else None,
                'effective_quantity': float(line.effective_qty),
                'received_quantity': float(line.received_quantity) if line.received_quantity is not None else None,
                'notes':             line.notes,
            }
            for line in tr.items.select_related('item').all()
        ]

        # QR code — encodes the transfer number for scanning on receipt
        qr_b64 = None
        try:
            import base64, io, qrcode
            qr = qrcode.QRCode(version=1, box_size=4, border=2,
                               error_correction=qrcode.constants.ERROR_CORRECT_L)
            qr.add_data(tr.request_number)
            qr.make(fit=True)
            img = qr.make_image(fill_color='black', back_color='white')
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            qr_b64 = base64.b64encode(buf.getvalue()).decode()
        except Exception:
            pass  # qrcode not installed or error — omit QR silently

        receipt = {
            'doc_type':              'transfer',
            'request_number':        tr.request_number,
            'status':                tr.status,
            'status_label':          tr.status_label_ar,
            'requesting_branch':     (tr.requesting_branch.name_ar or tr.requesting_branch.name)
                                      if tr.requesting_branch_id else '—',
            'supplying_branch':      (tr.supplying_branch.name_ar or tr.supplying_branch.name)
                                      if tr.supplying_branch_id else '—',
            'created_by':            tr.created_by.full_name if tr.created_by_id else '—',
            'reviewed_by':           tr.reviewed_by.full_name if tr.reviewed_by_id else None,
            'erp_reference':         tr.erp_reference or None,
            'delivery_person_name':  tr.delivery_person_name or None,
            'notes':                 tr.notes,
            'rejection_reason':      tr.rejection_reason or None,
            'created_at':            tr.created_at.isoformat(),
            'submitted_at':          tr.submitted_at.isoformat() if tr.submitted_at else None,
            'reviewed_at':           tr.reviewed_at.isoformat() if tr.reviewed_at else None,
            'sent_to_erp_at':        tr.sent_to_erp_at.isoformat() if tr.sent_to_erp_at else None,
            'dispatched_at':         tr.dispatched_at.isoformat() if tr.dispatched_at else None,
            'completed_at':          tr.completed_at.isoformat() if tr.completed_at else None,
            'items':                 items_data,
            'total_items':           len(items_data),
            'printed_by':            profile.full_name if profile else '—',
            'printed_at':            timezone.now().isoformat(),
            'qr_code_base64':        qr_b64,
        }
        return Response(receipt)

    # ── Transfer Analytics ────────────────────────────────────────────────────

    @action(detail=False, methods=['get'])
    def analytics(self, request):
        """
        GET /api/transfers/analytics/?days=30
        KPIs + top items + branch flow + rejection-by-branch.
        """
        from django.db.models import Count, Q, Sum
        from datetime import timedelta

        profile = _profile(request)
        if not profile:
            return Response({'detail': 'مطلوب تسجيل الدخول'}, status=status.HTTP_401_UNAUTHORIZED)
        # an Analytics hub report: analytics view, as the middleware maps it (UAT W2, 2026-11-19)
        from core.permissions import deny_unless
        denied = deny_unless(request, 'analytics', 'view')
        if denied is not None:
            return denied

        days = max(1, min(int(request.query_params.get('days', 30)), 365))
        since = timezone.now() - timedelta(days=days)

        qs = TransferRequest.objects.filter(created_at__gte=since)

        # Branch-scope the same way the list view does
        qs = _visible_transfers(qs, request.user)

        total     = qs.count()
        completed = qs.filter(status='completed').count()
        rejected  = qs.filter(status='rejected').count()
        pending   = qs.filter(status='pending').count()

        # Average cycle time: submitted → completed (in hours)
        avg_cycle = None
        completed_timed = qs.filter(
            status='completed',
            submitted_at__isnull=False,
            completed_at__isnull=False,
        ).values_list('submitted_at', 'completed_at')
        if completed_timed:
            durations = [
                (c - s).total_seconds() / 3600
                for s, c in completed_timed
                if s and c
            ]
            avg_cycle = round(sum(durations) / len(durations), 1) if durations else None

        # Average response time: submitted → reviewed (in hours)
        avg_response = None
        reviewed_timed = qs.filter(
            submitted_at__isnull=False,
            reviewed_at__isnull=False,
        ).values_list('submitted_at', 'reviewed_at')
        if reviewed_timed:
            durations = [
                (r - s).total_seconds() / 3600
                for s, r in reviewed_timed
                if s and r
            ]
            avg_response = round(sum(durations) / len(durations), 1) if durations else None

        # Top transferred items
        top_items = list(
            TransferRequestItem.objects
            .filter(request__in=qs)
            .values('item__name', 'item__softech_id')
            .annotate(request_count=Count('id'), total_qty=Sum('quantity'))
            .order_by('-request_count')[:20]
        )

        # Branch-to-branch flow
        branch_flow = list(
            qs.filter(supplying_branch__isnull=False)
            .values('requesting_branch__name_ar', 'supplying_branch__name_ar')
            .annotate(count=Count('id'))
            .order_by('-count')[:10]
        )

        # Rejection rate by supplying branch
        rejection_by_branch = list(
            qs.filter(supplying_branch__isnull=False)
            .values('supplying_branch__name_ar')
            .annotate(
                total=Count('id'),
                rejected=Count('id', filter=Q(status='rejected')),
            )
            .order_by('-total')[:10]
        )

        return Response({
            'period_days': days,
            'kpis': {
                'total':               total,
                'completed':           completed,
                'rejected':            rejected,
                'pending':             pending,
                'completion_rate':     round(completed / total * 100, 1) if total else 0,
                'rejection_rate':      round(rejected  / total * 100, 1) if total else 0,
                'avg_cycle_hours':     avg_cycle,
                'avg_response_hours':  avg_response,
            },
            'top_items':           top_items,
            'branch_flow':         branch_flow,
            'rejection_by_branch': rejection_by_branch,
        })

    # ── Discrepancy Report ────────────────────────────────────────────────────

    @action(detail=False, methods=['get'], url_path='discrepancy-report')
    def discrepancy_report(self, request):
        """
        GET /api/transfers/discrepancy-report/
        Returns completed transfers where received_quantity differs from approved_quantity.
        Admin, purchasing and supervisors (branch oversight — Batch 4, Z-11h, overblock decision 7).
        """
        from django.db.models import F
        from django.db.models.functions import Coalesce

        profile = _profile(request)
        if not profile or profile.role not in ('admin', 'purchasing', 'supervisor'):
            return Response(
                {'detail': 'هذا التقرير مخصص للمشرفين ومسؤولي المشتريات فقط'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Sortable grid: the server sorts ALL discrepancies and THEN keeps the first 200 (whitelisted ?ordering=).
        from django.db.models.functions import Abs
        order = explicit_order_by(request.query_params.get('ordering'), {
            'request_number': 'request__request_number', 'item_name': 'item__name',
            'supplying_branch': 'supplying_sort', 'approved_quantity': 'expected_qty',
            'received_quantity': 'received_quantity', 'discrepancy': 'delta_abs',
            'completed_at': 'request__completed_at',
        }, default=('-request__completed_at',))
        lines = (
            TransferRequestItem.objects
            .annotate(expected_qty=Coalesce('packed_quantity', 'approved_quantity'))   # = effective_qty
            .filter(
                request__status='completed',
                expected_qty__isnull=False,
                received_quantity__isnull=False,
            )
            .exclude(expected_qty=F('received_quantity'))
            .select_related(
                'request__requesting_branch',
                'request__supplying_branch',
                'item',
            )
            .annotate(supplying_sort=branch_label('request__supplying_branch'),
                      delta_abs=Abs(F('expected_qty') - F('received_quantity')))
            .order_by(*order)[:200]
        )

        data = []
        for line in lines:
            approved = float(line.expected_qty)       # what left the branch: packed, else approved
            true_approved = float(line.approved_quantity) if line.approved_quantity is not None else approved
            received = float(line.received_quantity)
            delta    = approved - received
            pct      = round(delta / approved * 100, 1) if approved else 0
            data.append({
                'request_number':    line.request.request_number,
                'request_id':        line.request_id,
                'completed_at':      line.request.completed_at.isoformat() if line.request.completed_at else None,
                'requesting_branch': (line.request.requesting_branch.name_ar or line.request.requesting_branch.name)
                                     if line.request.requesting_branch_id else '—',
                'supplying_branch':  (line.request.supplying_branch.name_ar or line.request.supplying_branch.name)
                                     if line.request.supplying_branch_id else '—',
                'item_name':         line.item.name,
                'item_code':         line.item.softech_id,
                'approved_quantity': true_approved,
                'expected_quantity': approved,
                'received_quantity': received,
                'discrepancy':       round(delta, 3),
                'discrepancy_pct':   pct,
                'short':             delta > 0,
            })

        return Response({'discrepancies': data, 'total': len(data)})

    # ── WhatsApp Share ─────────────────────────────────────────────────────────

    @action(detail=True, methods=['post'], url_path='share-whatsapp')
    def share_whatsapp(self, request, pk=None):
        """
        POST /api/transfers/{id}/share-whatsapp/

        Generates a WhatsApp-ready message and logs the share event.
        """
        tr      = self.get_object()
        profile = _profile(request)

        req_branch  = (tr.requesting_branch.name_ar or tr.requesting_branch.name) if tr.requesting_branch_id else '—'
        sup_branch  = (tr.supplying_branch.name_ar  or tr.supplying_branch.name)  if tr.supplying_branch_id  else '—'
        created_str = tr.created_at.strftime('%Y-%m-%d %H:%M')

        lines = [
            '🔀 *طلب تحويل مخزون — صيدليات الرزيقي*',
            f'رقم الطلب: {tr.request_number}',
            f'الحالة: {tr.status_label_ar}',
            f'من فرع: {req_branch}',
            f'إلى فرع: {sup_branch}',
            '',
            '*الأصناف:*',
        ]
        for line in tr.items.select_related('item').all():
            item_code = f' [{line.item.softech_id}]' if line.item.softech_id else ''
            lines.append(f'• {line.item.name}{item_code} × {line.quantity}' +
                         (f' ({line.notes})' if line.notes else ''))
        if tr.notes:
            lines += ['', f'ملاحظات: {tr.notes}']
        if tr.erp_reference:
            lines += [f'مرجع ERP: {tr.erp_reference}']
        lines += ['', f'التاريخ: {created_str}']

        message_text = '\n'.join(lines)

        _system_log(tr, f'تم مشاركة الطلب عبر واتساب بواسطة {profile.full_name if profile else "النظام"}')

        return Response({'message_text': message_text})

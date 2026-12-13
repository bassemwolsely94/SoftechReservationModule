from decimal import Decimal
from rest_framework import serializers
from apps.notifications.phone_alerts.hooks import RECORD_EVENTS, PhoneAlertStatusMixin, PhoneAlertWriteMixin
from .models import TransferLot, TransferRequest, TransferRequestItem, TransferRequestMessage
from apps.catalog.models import ItemStock
from apps.data_lifecycle.display import RetentionNoteMixin


# ── Item line serializers ─────────────────────────────────────────────────────

class TransferLotSerializer(serializers.ModelSerializer):
    class Meta:
        model  = TransferLot
        fields = ['id', 'expiry', 'storecode', 'batch', 'qty', 'unit', 'packed_qty']


class TransferRequestItemSerializer(serializers.ModelSerializer):
    item_name       = serializers.CharField(source='item.name',             read_only=True)
    item_softech_id = serializers.CharField(source='item.softech_id',       read_only=True)
    item_scientific = serializers.CharField(source='item.name_scientific',  read_only=True)
    item_sale_price = serializers.DecimalField(
        source='item.pack_price', max_digits=10, decimal_places=3, read_only=True
    )
    available_stock = serializers.FloatField(
        source='available_stock_at_destination', read_only=True
    )
    lots = TransferLotSerializer(many=True, read_only=True)

    class Meta:
        model  = TransferRequestItem
        fields = [
            'id', 'item', 'item_name', 'item_softech_id', 'item_scientific',
            'item_sale_price', 'quantity', 'approved_quantity', 'packed_quantity', 'received_quantity',
            'notes', 'available_stock', 'lots',
        ]


class TransferRequestItemWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model  = TransferRequestItem
        fields = ['item', 'quantity', 'notes']

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError('الكمية يجب أن تكون أكبر من صفر')
        return value


# ── Message serializers ───────────────────────────────────────────────────────

class TransferRequestMessageSerializer(RetentionNoteMixin, serializers.ModelSerializer):
    retention_fields = ('attachment', 'voice_note')
    created_by_name   = serializers.CharField(source='created_by.full_name', read_only=True)
    created_by_id     = serializers.IntegerField(source='created_by.id',     read_only=True)
    created_by_role   = serializers.CharField(source='created_by.role',      read_only=True)
    created_by_branch = serializers.CharField(source='created_by.branch_name', read_only=True)
    type_icon         = serializers.SerializerMethodField()
    attachment_url    = serializers.SerializerMethodField()
    voice_note_url    = serializers.SerializerMethodField()
    deleted_by_name   = serializers.SerializerMethodField()
    can_delete        = serializers.SerializerMethodField()

    def get_type_icon(self, obj):
        return {'message': '💬', 'system': '⚙️', 'note': '📝'}.get(obj.message_type, '💬')

    def get_attachment_url(self, obj):
        if obj.is_deleted or not obj.attachment:
            return None
        request = self.context.get('request')
        return request.build_absolute_uri(obj.attachment.url) if request else None

    def get_voice_note_url(self, obj):
        if obj.is_deleted or not obj.voice_note:
            return None
        request = self.context.get('request')
        return request.build_absolute_uri(obj.voice_note.url) if request else None

    def get_deleted_by_name(self, obj):
        return obj.deleted_by.full_name if obj.deleted_by_id else None

    def get_can_delete(self, obj):
        if obj.is_deleted or obj.message_type == 'system':
            return False
        request = self.context.get('request')
        if not request:
            return False
        profile = getattr(request.user, 'staff_profile', None)
        if not profile:
            return False
        if profile.role == 'admin':
            return True
        return obj.created_by_id == profile.id

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.is_deleted:
            data['message']        = None
            data['attachment_url'] = None
            data['voice_note_url'] = None
        return data

    class Meta:
        model  = TransferRequestMessage
        fields = [
            'id', 'message_type', 'type_icon', 'message',
            'created_by', 'created_by_id', 'created_by_name',
            'created_by_role', 'created_by_branch',
            'created_at',
            'attachment_url', 'voice_note_url',
            'is_deleted', 'deleted_at', 'deleted_by_name',
            'can_delete',
        ]
        read_only_fields = ['created_at', 'created_by']


class TransferRequestMessageCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model  = TransferRequestMessage
        fields = ['message_type', 'message', 'attachment', 'voice_note']

    def validate(self, data):
        has_message    = bool((data.get('message') or '').strip())
        has_attachment = bool(data.get('attachment'))
        has_voice      = bool(data.get('voice_note'))
        if not has_message and not has_attachment and not has_voice:
            raise serializers.ValidationError(
                'يجب كتابة رسالة أو إرفاق صورة أو تسجيل ملاحظة صوتية'
            )
        return data


# ── Request list serializer ───────────────────────────────────────────────────

class TransferRequestListSerializer(PhoneAlertStatusMixin, serializers.ModelSerializer):
    phone_alert_model = TransferRequest
    phone_alert_status = serializers.SerializerMethodField()
    phone_alert_remark = serializers.SerializerMethodField()
    requesting_branch_name = serializers.SerializerMethodField()
    supplying_branch_name  = serializers.SerializerMethodField()
    created_by_name        = serializers.SerializerMethodField()
    reviewed_by_name       = serializers.SerializerMethodField()
    status_label           = serializers.CharField(source='status_label_ar', read_only=True)
    status_color           = serializers.CharField(read_only=True)
    total_items            = serializers.SerializerMethodField()

    def get_requesting_branch_name(self, obj):
        b = obj.requesting_branch
        return (b.name_ar or b.name) if b else '—'

    def get_supplying_branch_name(self, obj):
        b = obj.supplying_branch
        return (b.name_ar or b.name) if b else '—'

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by_id else '—'

    def get_reviewed_by_name(self, obj):
        return obj.reviewed_by.full_name if obj.reviewed_by_id else None

    def get_total_items(self, obj):
        # Use prefetch cache to avoid N+1 on list view
        cache = getattr(obj, '_prefetched_objects_cache', {})
        if 'items' in cache:
            return len(cache['items'])
        return obj.items.count()

    class Meta:
        model  = TransferRequest
        fields = [
            'id', 'request_number',
            'requesting_branch', 'requesting_branch_name',
            'supplying_branch', 'supplying_branch_name',
            'status', 'status_label', 'status_color',
            'created_by_name', 'reviewed_by_name',
            'total_items',
            'notes',
            'phone_alert', 'phone_alert_status', 'phone_alert_remark',
            'created_at', 'updated_at', 'submitted_at',
        ]


# ── Request detail serializer ─────────────────────────────────────────────────

class TransferRequestDetailSerializer(PhoneAlertStatusMixin, serializers.ModelSerializer):
    phone_alert_model = TransferRequest
    phone_alert_status = serializers.SerializerMethodField()
    phone_alert_remark = serializers.SerializerMethodField()
    requesting_branch_name = serializers.SerializerMethodField()
    supplying_branch_name  = serializers.SerializerMethodField()
    requesting_branch_id   = serializers.SerializerMethodField()
    supplying_branch_id    = serializers.SerializerMethodField()
    created_by_name        = serializers.SerializerMethodField()
    created_by_branch      = serializers.SerializerMethodField()
    reviewed_by_name       = serializers.SerializerMethodField()
    sent_to_erp_by_name    = serializers.SerializerMethodField()
    dispatched_by_name     = serializers.SerializerMethodField()

    def get_requesting_branch_name(self, obj):
        b = obj.requesting_branch
        return (b.name_ar or b.name) if b else '—'

    def get_supplying_branch_name(self, obj):
        b = obj.supplying_branch
        return (b.name_ar or b.name) if b else '—'

    def get_requesting_branch_id(self, obj):
        return obj.requesting_branch_id

    def get_supplying_branch_id(self, obj):
        return obj.supplying_branch_id

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by_id else '—'

    def get_created_by_branch(self, obj):
        return obj.created_by.branch_name if obj.created_by_id else None

    def get_reviewed_by_name(self, obj):
        return obj.reviewed_by.full_name if obj.reviewed_by_id else None

    def get_sent_to_erp_by_name(self, obj):
        return obj.sent_to_erp_by.full_name if obj.sent_to_erp_by_id else None

    def get_dispatched_by_name(self, obj):
        return obj.dispatched_by.full_name if obj.dispatched_by_id else None

    # ── Nested / computed fields (declared here so DRF picks them up) ─────────
    status_label            = serializers.CharField(source='status_label_ar', read_only=True)
    status_color            = serializers.CharField(read_only=True)
    items                   = TransferRequestItemSerializer(many=True, read_only=True)
    messages                = serializers.SerializerMethodField()

    # ── RBAC-aware action flags ───────────────────────────────────────────────
    # Rules:
    #   is_editable / can_submit / can_cancel : requesting branch + HQ
    #   can_approve / can_reject / can_request_revision / can_send_to_erp / can_dispatch :
    #       supplying branch + HQ
    #   can_complete : requesting branch + HQ (they receive the goods)

    is_editable          = serializers.SerializerMethodField()
    can_submit           = serializers.SerializerMethodField()
    can_approve          = serializers.SerializerMethodField()
    can_reject           = serializers.SerializerMethodField()
    can_request_revision = serializers.SerializerMethodField()
    can_send_to_erp      = serializers.SerializerMethodField()
    can_dispatch         = serializers.SerializerMethodField()
    can_cancel           = serializers.SerializerMethodField()
    can_complete         = serializers.SerializerMethodField()
    can_pack             = serializers.SerializerMethodField()
    can_prepare          = serializers.SerializerMethodField()
    approve_refusal      = serializers.SerializerMethodField()
    prepared_by_name     = serializers.SerializerMethodField()
    packed_by_name       = serializers.SerializerMethodField()
    direct_available     = serializers.SerializerMethodField()
    direct_refusal       = serializers.SerializerMethodField()
    robot_available      = serializers.SerializerMethodField()
    robot_refusal        = serializers.SerializerMethodField()
    can_retry_write      = serializers.SerializerMethodField()
    can_resolve_write    = serializers.SerializerMethodField()

    def _profile(self):
        # Cache so we don't traverse the request → user → staff_profile chain
        # once per can_* getter (9 getters would otherwise each do it)
        if not hasattr(self, '_profile_cache'):
            request = self.context.get('request')
            self._profile_cache = getattr(request.user, 'staff_profile', None) if request else None
        return self._profile_cache

    def _is_hq(self, profile):
        return profile and profile.role in ('admin', 'purchasing', 'call_center')

    def _is_requesting_side(self, profile, obj):
        """Requesting branch staff OR HQ."""
        if not profile:
            return False
        if self._is_hq(profile):
            return True
        return bool(profile.branch_id and profile.branch_id == obj.requesting_branch_id)

    def _is_supplying_side(self, profile, obj):
        """Supplying branch staff OR HQ (admin/purchasing only, not call_center)."""
        if not profile:
            return False
        if profile.role in ('admin', 'purchasing'):
            return True
        return bool(profile.branch_id and profile.branch_id == obj.supplying_branch_id)

    def get_messages(self, obj):
        msgs = obj.messages.select_related('created_by__user').order_by('created_at')
        return TransferRequestMessageSerializer(
            msgs, many=True, context=self.context
        ).data

    def get_is_editable(self, obj):
        return obj.is_editable and self._is_requesting_side(self._profile(), obj)

    def get_can_submit(self, obj):
        return obj.can_submit and self._is_requesting_side(self._profile(), obj)

    def get_can_approve(self, obj):
        # two-person rule: the approver roles / group-11 manager of the SENDING branch, never the preparer
        return obj.can_approve and self.get_approve_refusal(obj) is None

    def get_can_prepare(self, obj):
        from . import approval
        return approval.can_prepare(self._profile())

    def get_can_pack(self, obj):
        from . import approval
        return bool(obj.can_pack and approval.may_pack(self._profile(), obj))

    def _direct_reason(self, obj):
        """'' when direct is available for the requesting user; only meaningful while pending."""
        if not hasattr(self, '_direct_cache'):
            self._direct_cache = {}
        if obj.pk not in self._direct_cache:
            profile = self._profile()
            if profile is None or obj.status != 'pending':
                reason = None
            else:
                from apps.branches.models import HQNotConfigured
                from . import writer
                try:
                    reason = writer.direct_refusal(obj, profile)
                except HQNotConfigured:
                    reason = writer.REFUSE_HQ
            self._direct_cache[obj.pk] = reason
        return self._direct_cache[obj.pk]

    def get_direct_available(self, obj):
        return self._direct_reason(obj) == ''

    def get_direct_refusal(self, obj):
        return self._direct_reason(obj) or ''

    def _robot_reason(self, obj):
        """'' when the robot route is open for this transfer; only meaningful before packing is done."""
        if not hasattr(self, '_robot_cache'):
            self._robot_cache = {}
        if obj.pk not in self._robot_cache:
            from . import robot
            self._robot_cache[obj.pk] = robot.robot_refusal(obj) if obj.status in ('pending', 'approved') else ''
        return self._robot_cache[obj.pk]

    def get_robot_available(self, obj):
        return self._robot_reason(obj) == ''

    def get_robot_refusal(self, obj):
        return self._robot_reason(obj)

    def get_can_retry_write(self, obj):
        """The state rule is writer.retry_case (one rule) + who may pack."""
        from . import approval, writer
        return bool(approval.may_pack(self._profile(), obj) and writer.retry_case(obj))

    def get_can_resolve_write(self, obj):
        """The same state rule as the resolve-write view (writer.resolve_case) + the approver rule."""
        from . import approval, writer
        request = self.context.get('request')
        if not request or approval.approver_refusal(request.user, obj) is not None:
            return False
        return bool(writer.resolve_case(obj))

    def get_prepared_by_name(self, obj):
        return obj.prepared_by.full_name if obj.prepared_by_id else None

    def get_packed_by_name(self, obj):
        return obj.packed_by.full_name if obj.packed_by_id else None

    def get_approve_refusal(self, obj):
        from . import approval
        request = self.context.get('request')
        return approval.approve_refusal(request.user, obj) if request else None

    def get_can_reject(self, obj):
        return obj.can_reject and self._is_supplying_side(self._profile(), obj)

    def get_can_request_revision(self, obj):
        return obj.can_request_revision and self._is_supplying_side(self._profile(), obj)

    def get_can_send_to_erp(self, obj):
        return obj.can_send_to_erp and self._is_supplying_side(self._profile(), obj)

    def get_can_dispatch(self, obj):
        return obj.can_dispatch and self._is_supplying_side(self._profile(), obj)

    def get_can_cancel(self, obj):
        if obj.status == 'packed':
            from . import approval
            request = self.context.get('request')
            return bool(request) and approval.approver_refusal(request.user, obj) is None
        return obj.can_cancel and self._is_requesting_side(self._profile(), obj)

    def get_can_complete(self, obj):
        return (obj.status == 'sent_to_erp') and self._is_requesting_side(self._profile(), obj)

    # ERP match verification
    can_check_erp_match = serializers.SerializerMethodField()

    def get_can_check_erp_match(self, obj):
        """
        Admin / purchasing can trigger ERP match check.
        Works even without erp_reference — auto-search mode will scan stktransm
        by branch + items + date to discover the document automatically.
        """
        profile = self._profile()
        return (
            obj.status in ('sent_to_erp', 'completed')
            and profile is not None
            and profile.role in ('admin', 'purchasing')
        )

    # Linked SOFTECH in-transit document(s) — the fulfillment side of this
    # request once it's been issued as a 125. Lets the UI deep-link a request
    # to its live shipment tracking (apps/transits).
    in_transit_docs = serializers.SerializerMethodField()

    def get_in_transit_docs(self, obj):
        return [
            {
                'id':             tt.id,
                'erp_doc_number': tt.erp_doc_number,
                'transit_status': tt.transit_status,
                'transit_status_display': tt.get_transit_status_display(),
                'days_in_transit': tt.days_in_transit,
            }
            for tt in obj.in_transit_records.all().order_by('-issue_date')
        ]

    # Live stock at destination for all items
    destination_stock = serializers.SerializerMethodField()

    def get_destination_stock(self, obj):
        if not obj.supplying_branch_id:
            return {}
        from apps.catalog.models import EXCLUDED_STORE_CODES
        from django.db.models import Sum
        item_ids = set(obj.items.values_list('item_id', flat=True))
        if not item_ids:
            return {}
        rows = (
            ItemStock.objects
            .filter(item_id__in=item_ids, branch=obj.supplying_branch)
            .exclude(softech_store_code__in=EXCLUDED_STORE_CODES)
            .values('item_id')
            .annotate(qty=Sum('quantity_on_hand'))
        )
        return {str(r['item_id']): float(r['qty'] or 0) for r in rows}

    class Meta:
        model  = TransferRequest
        fields = [
            'id', 'request_number',
            'requesting_branch', 'requesting_branch_name', 'requesting_branch_id',
            'supplying_branch', 'supplying_branch_name', 'supplying_branch_id',
            'status', 'status_label', 'status_color',
            'created_by', 'created_by_name', 'created_by_branch',
            'reviewed_by', 'reviewed_by_name',
            'sent_to_erp_by_name',
            'notes', 'rejection_reason', 'revision_notes',
            'erp_reference',
            'is_editable', 'can_submit', 'can_approve', 'can_reject',
            'can_request_revision', 'can_send_to_erp', 'can_cancel', 'can_complete',
            'items', 'messages', 'destination_stock', 'in_transit_docs',
            'created_at', 'updated_at', 'submitted_at',
            'reviewed_at', 'sent_to_erp_at', 'completed_at',
            # Delivery tracking
            'delivery_person_name', 'dispatched_at', 'dispatched_by',
            'dispatched_by_name', 'can_dispatch',
            # ERP match verification
            'erp_match_status', 'erp_matched_at', 'erp_match_doc_code',
            'erp_match_doc_date', 'erp_match_doc_value', 'erp_match_user_code',
            'erp_match_user_id', 'erp_match_user_name', 'erp_match_trans_time',
            'erp_match_store_code', 'erp_matched_items', 'erp_last_checked',
            'erp_check_attempts', 'erp_match_detail', 'can_check_erp_match',
            'phone_alert', 'phone_alert_status', 'phone_alert_remark',
            # Prepare / pack route
            'prepared_by', 'prepared_at', 'packed_by', 'packed_at',
            'vehicle', 'source_kind', 'source_ref', 'can_pack', 'can_prepare', 'approve_refusal',
            'prepared_by_name', 'packed_by_name',
            'direct_available', 'direct_refusal', 'robot_available', 'robot_refusal', 'write_error', 'can_retry_write', 'can_resolve_write',
        ]
        read_only_fields = [
            'prepared_by', 'prepared_at', 'packed_by', 'packed_at',
            'vehicle', 'source_kind', 'source_ref',
            'phone_alert', 'request_number', 'created_by', 'reviewed_by',
            'submitted_at', 'reviewed_at', 'sent_to_erp_at', 'completed_at',
            'dispatched_at', 'dispatched_by',
        ]


# ── Create / update serializers ───────────────────────────────────────────────

class TransferRequestCreateSerializer(PhoneAlertWriteMixin, serializers.ModelSerializer):
    items = TransferRequestItemWriteSerializer(many=True, required=False)

    phone_alert_events = RECORD_EVENTS['transfer']

    class Meta:
        model  = TransferRequest
        fields = [
            'id', 'requesting_branch', 'supplying_branch', 'notes', 'items', 'phone_alert',
        ]
        read_only_fields = ['id']

    def validate(self, data):
        if data.get('requesting_branch') == data.get('supplying_branch'):
            raise serializers.ValidationError(
                'الفرع الطالب والفرع المصدر لا يمكن أن يكونا نفس الفرع'
            )
        return super().validate(data)

    def create(self, validated_data):
        items_data = validated_data.pop('items', [])
        request = TransferRequest.objects.create(**validated_data)
        for item_data in items_data:
            TransferRequestItem.objects.create(request=request, **item_data)
        return request


class TransferRequestUpdateSerializer(PhoneAlertWriteMixin, serializers.ModelSerializer):
    class Meta:
        model  = TransferRequest
        fields = ['notes', 'requesting_branch', 'supplying_branch', 'phone_alert']

    phone_alert_events = RECORD_EVENTS['transfer']

    def validate(self, data):
        instance = self.instance
        if instance and not instance.is_editable:
            raise serializers.ValidationError(
                'لا يمكن تعديل هذا الطلب في حالته الحالية'
            )
        src = data.get('requesting_branch', instance.requesting_branch if instance else None)
        dst = data.get('supplying_branch', instance.supplying_branch if instance else None)
        if src and dst and src == dst:
            raise serializers.ValidationError('الفرع الطالب والفرع المصدر لا يمكن أن يكونا نفس الفرع')
        return super().validate(data)


# ── Action serializers ────────────────────────────────────────────────────────

class RejectSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(min_length=5)


class RevisionSerializer(serializers.Serializer):
    revision_notes = serializers.CharField(min_length=5)


class SendToERPSerializer(serializers.Serializer):
    erp_reference = serializers.CharField(required=False, allow_blank=True)


# ── Partial-fulfillment serializers ───────────────────────────────────────────

class ApproveLineSerializer(serializers.Serializer):
    item_id          = serializers.IntegerField()
    approved_quantity = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=Decimal('0'),
    )


class ApproveWithQuantitiesSerializer(serializers.Serializer):
    """Optional item-level quantities on the approve action."""
    items = ApproveLineSerializer(many=True, required=False, default=list)


class ApproveSerializer(ApproveWithQuantitiesSerializer):
    """Approve with the route (vehicle). Only «manual» is available now; the view answers 400 for
    the other two with «غير متاح بعد»."""
    vehicle = serializers.ChoiceField(choices=['manual', 'direct', 'robot'])


class LotWriteSerializer(serializers.Serializer):
    expiry = serializers.DateField()
    storecode = serializers.CharField(max_length=10)
    batch = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    qty = serializers.DecimalField(max_digits=12, decimal_places=5, min_value=Decimal('0.00001'))
    unit = serializers.ChoiceField(choices=['pack', 'strip'], default='pack')


class LotLineSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    lots = LotWriteSerializer(many=True)


class LotsBodySerializer(serializers.Serializer):
    lines = LotLineSerializer(many=True)


class PackLineSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    packed_quantity = serializers.DecimalField(max_digits=10, decimal_places=3, min_value=Decimal('0'))


class PackSerializer(serializers.Serializer):
    lines = PackLineSerializer(many=True)


class ReceiveLineSerializer(serializers.Serializer):
    item_id           = serializers.IntegerField()
    received_quantity = serializers.DecimalField(
        max_digits=10, decimal_places=3, min_value=Decimal('0'),
    )


class CompleteWithReceiptSerializer(serializers.Serializer):
    """Optional per-item received quantities on the complete action."""
    items = ReceiveLineSerializer(many=True, required=False, default=list)

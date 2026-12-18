from rest_framework import serializers

from config.writers import WRITER_FLAGS, writer_allowed

from .models import ParityCase, WriterBranchGate


def _who(profile):
    if profile is None:
        return ''
    u = profile.user
    return u.get_full_name() or u.username


class GateSerializer(serializers.ModelSerializer):
    protects = serializers.SerializerMethodField()
    branch_code = serializers.CharField(source='branch.softech_branch_id', read_only=True)
    branch_name = serializers.SerializerMethodField()
    global_on = serializers.SerializerMethodField()
    changed_by = serializers.SerializerMethodField()

    class Meta:
        model = WriterBranchGate
        fields = ['id', 'flag', 'protects', 'branch_code', 'branch_name', 'is_on', 'global_on',
                  'signed_off_at', 'changed_by', 'reason', 'changed_at']

    def get_protects(self, obj):
        return WRITER_FLAGS.get(obj.flag, {}).get('protects', '')

    def get_branch_name(self, obj):
        return obj.branch.name_ar or obj.branch.name

    def get_global_on(self, obj):
        cache = self.context.setdefault('_global_on', {})
        if obj.flag not in cache:
            cache[obj.flag] = writer_allowed(obj.flag)
        return cache[obj.flag]

    def get_changed_by(self, obj):
        return _who(obj.changed_by)


class ParityCaseSerializer(serializers.ModelSerializer):
    """Privacy (ruling 7): only which table / kind / column differs — never a key or a row value."""
    branch_code = serializers.CharField(source='branch.softech_branch_id', read_only=True)
    differences_count = serializers.SerializerMethodField()
    differences = serializers.SerializerMethodField()

    class Meta:
        model = ParityCase
        fields = ['id', 'workflow', 'flag', 'branch_code', 'stamp', 'status', 'last_result', 'differences_count',
                  'differences', 'checks', 'first_checked_at', 'last_checked_at']

    def get_differences_count(self, obj):
        return len(obj.differences or [])

    def get_differences(self, obj):
        return [{'table': d.get('table'), 'kind': d.get('kind'), 'column': d.get('column')}
                for d in (obj.differences or []) if isinstance(d, dict)]


class SwitchSerializer(serializers.Serializer):
    flag = serializers.CharField(max_length=64)
    branch_code = serializers.CharField(max_length=32)
    on = serializers.BooleanField()
    reason = serializers.CharField(allow_blank=True, required=False, default='')
    owner_signed_off = serializers.BooleanField(required=False, default=False)

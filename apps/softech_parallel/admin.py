from django.contrib import admin

from .models import WriterBranchGate


@admin.register(WriterBranchGate)
class WriterBranchGateAdmin(admin.ModelAdmin):
    list_display = ('flag', 'branch', 'is_on', 'signed_off_at', 'changed_by', 'changed_at')
    list_filter = ('flag', 'is_on')
    readonly_fields = ('flag', 'branch', 'is_on', 'signed_off_at', 'changed_by', 'reason', 'changed_at')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

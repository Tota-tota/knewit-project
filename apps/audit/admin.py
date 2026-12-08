from django.contrib import admin
from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'actor',
        'action',
        'target_type',
        'target_id',
        'created_at'
    )

    list_filter = ('action', 'target_type', 'created_at')

    search_fields = (
        'actor__username',
        'action',
        'target_type'
    )

    readonly_fields = (
        'actor',
        'action',
        'target_type',
        'target_id',
        'details',
        'created_at'
    )

    ordering = ('-created_at',)
    list_per_page = 50
    actions = None

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
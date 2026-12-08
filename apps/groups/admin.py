from django.contrib import admin
from .models import Group, Enrollment


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'name',
        'course',
        'is_active',
        'created_at'
    )

    list_filter = ('is_active', 'course')
    search_fields = ('name', 'course__title')


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'student',
        'group',
        'is_active',
        'enrolled_at'
    )

    list_filter = ('is_active', 'group')
    search_fields = (
        'student__username',
        'group__name'
    )
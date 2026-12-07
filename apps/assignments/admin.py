from django.contrib import admin

from .models import Assignment, Submission

@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ('task_name', 'author', 'deadline', 'created_at')
    list_filter = ('author', 'deadline')
    search_fields = ('task_name', 'description', 'author__username')


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = ('assignment', 'student', 'status', 'submitted_at')
    list_filter = ('status', 'assignment', 'assignment__author')
    search_fields = ('assignment__task_name', 'student__username', 'description')
    list_select_related = ('assignment', 'student')
    
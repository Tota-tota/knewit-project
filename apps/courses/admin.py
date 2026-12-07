from django.contrib import admin
from .models import Course

@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'teacher', 'is_active', 'created_at')
    list_filter = ('is_active', 'teacher')
    search_fields = ('title', 'description')
    readonly_fields = ('created_at', 'updated_at')
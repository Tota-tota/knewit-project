from django import forms
from django.contrib import admin

from .models import Module, Lesson, Material


class ContentAdmin(admin.ModelAdmin):

    ordering = ['order', 'id']
    search_fields = ['title']
    list_filter = ['is_published']

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Module)
class ModuleAdmin(ContentAdmin):

    list_display = (
        'title',
        'course',
        'order',
        'is_published'
    )


@admin.register(Lesson)
class LessonAdmin(ContentAdmin):

    list_display = (
        'title',
        'module',
        'order',
        'is_published'
    )


class MaterialAdminForm(forms.ModelForm):

    class Meta:
        model = Material
        fields = '__all__'

    def clean(self):
        cleaned_data = super().clean()

        content = cleaned_data.get('content') or ''
        external_url = cleaned_data.get('external_url') or ''
        is_published = cleaned_data.get('is_published', False)

        if is_published and not content.strip() and not external_url.strip():
            raise forms.ValidationError(
                'Нельзя опубликовать пустой материал.'
            )

        return cleaned_data


@admin.register(Material)
class MaterialAdmin(ContentAdmin):

    form = MaterialAdminForm

    list_display = (
        'title',
        'lesson',
        'order',
        'is_published'
    )
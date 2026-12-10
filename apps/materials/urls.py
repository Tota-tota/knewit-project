from django.urls import path

from .views import (
    ModuleListView,
    ModuleDetailView,
    LessonListView,
    LessonDetailView,
    MaterialListView,
    MaterialDetailView
)


urlpatterns = [
    path('modules/', ModuleListView.as_view(), name='module_list'),
    path('modules/<int:pk>/', ModuleDetailView.as_view(), name='module_detail'),

    path('lessons/', LessonListView.as_view(), name='lesson_list'),
    path('lessons/<int:pk>/', LessonDetailView.as_view(), name='lesson_detail'),

    path('materials/', MaterialListView.as_view(), name='material_list'),
    path('materials/<int:pk>/', MaterialDetailView.as_view(), name='material_detail'),
]
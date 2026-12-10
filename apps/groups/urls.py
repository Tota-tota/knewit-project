from django.urls import path
from .views import (
    GroupListView,
    GroupDetailView,
    EnrollmentCreateView,
    EnrollmentDeactivateView,
    GroupStudentsView
)


urlpatterns = [
    path(
        '',
        GroupListView.as_view(),
        name='group-list'
    ),
    path(
        '<int:pk>/',
        GroupDetailView.as_view(),
        name='group-detail'
    ),
    path(
        '<int:pk>/enrollments/',
        EnrollmentCreateView.as_view(),
        name='enrollment-create'
    ),
    path(
        '<int:pk>/enrollments/<int:student_id>/',
        EnrollmentDeactivateView.as_view(),
        name='enrollment-deactivate'
    ),
    path(
        '<int:pk>/students/',
        GroupStudentsView.as_view(),
        name='group-students'
    ),
]
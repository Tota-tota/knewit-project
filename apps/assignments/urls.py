from django.urls import path

from . import views

urlpatterns = [
    path('', views.task_list, name = 'task_list'),
    path('create/', views.create_task, name = 'create_task'),
    path('<int:task_id>/', views.task_detail, name = 'task_detail'),
    path('<int:task_id>/edit/', views.update_task, name = 'update_task'),
    path('<int:task_id>/delete/', views.delete_task, name = 'delete_task'),

    path('<int:task_id>/submissions/', views.submission_list, name = 'submission_list'),
    path('submissions/<int:submission_id>/review/', views.review_submission, name = 'review_submission'),
    path('<int:task_id>/submit/', views.submit_task, name = 'submit_task'),
    path('<int:task_id>/my/', views.my_submission, name = 'my_submission'),
]
from django.urls import path
from . import views

urlpatterns =[
    path("login/", views.login_view, name="login"),
    path("teacher/", views.teacher_dashboard, name="teacher_dashboard"),
    path("teacher/lessons/<int:lesson_id>/classroom/", views.classroom_schedule, name="classroom-schedule"),
    path("student/", views.student_dashboard, name="student_dashboard"),
    path("manager/", views.manager_dashboard, name="manager_dashboard"),
    path("logout/",views.logout_view, name ="logout")
]

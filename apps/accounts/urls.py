from django.urls import path
from . import views

urlpatterns =[
    path("login/", views.login_view, name="login"),
    path("teacher/", views.teacher_dashboard, name="teacher_dashboard"),
    path("logout/",views.logout_view, name ="logout")
]
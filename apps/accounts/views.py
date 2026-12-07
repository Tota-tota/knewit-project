from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.contrib import messages

ROLE_DASHBOARDS = {
    "teacher": "teacher_dashboard",
    "student": "student_dashboard",
    "manager": "manager_dashboard",
}

def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request,username=username,password=password)
        if user != None:
            login(request,user)
            if user.role in ROLE_DASHBOARDS:
                return redirect(ROLE_DASHBOARDS[user.role])
            messages.error(request, "Кабинет для этой роли пока не готов")
        else:
            messages.error(request, "Неверное имя пользователя или пароль")
    return render(request, "accounts/login.html")

@login_required
def teacher_dashboard(request):
    if not request.user.role == "teacher":
        raise PermissionDenied
    return render(request, "dashboard/teacher.html")

@login_required
def student_dashboard(request):
    if not request.user.role == "student":
        raise PermissionDenied
    return render(request, "dashboard/student.html")

@login_required
def manager_dashboard(request):
    if not request.user.role == "manager":
        raise PermissionDenied
    return render(request, "dashboard/manager.html")


def logout_view(request):
    if request.method == "POST":
        logout(request)
        return redirect("login")
    return HttpResponseNotAllowed(["POST"])
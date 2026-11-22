from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from apps.accounts.models import User

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('username','role', 'email', 'first_name', 'last_name', 'is_staff', 'is_active')

    fieldsets = UserAdmin.fieldsets + (
        (None, {'fields': ( 'role',)}),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        (None, {'fields': ('role',)}),
    )

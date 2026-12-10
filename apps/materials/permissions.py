from rest_framework.permissions import BasePermission, SAFE_METHODS


class MaterialPermission(BasePermission):

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated or not user.is_active:
            return False

        if user.is_superuser:
            return True

        if request.method in SAFE_METHODS:
            return user.role in (
                'admin', 'manager', 'teacher', 'student'
            )

        return user.role in (
            'admin', 'manager', 'teacher'
        )
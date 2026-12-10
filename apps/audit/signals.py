from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out
)
from django.dispatch import receiver

from .models import AuditLog
from .services import log_action


@receiver(user_logged_in)
def log_user_login(sender, request, user, **kwargs):
    log_action(
        actor=user,
        action=AuditLog.Action.LOGIN,
        target_type='User',
        target_id=user.pk
    )


@receiver(user_logged_out)
def log_user_logout(sender, request, user, **kwargs):
    if user is not None and user.is_authenticated:
        log_action(
            actor=user,
            action=AuditLog.Action.LOGOUT,
            target_type='User',
            target_id=user.pk
        )
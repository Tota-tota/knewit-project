from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.groups.models import Enrollment

from .services import revoke_enrollment_access


@receiver(post_save, sender=Enrollment)
def revoke_inactive_enrollment(sender, instance, raw, using, **kwargs):
    if not raw and not instance.is_active:
        transaction.on_commit(
            lambda: revoke_enrollment_access(instance.pk, using), using=using
        )

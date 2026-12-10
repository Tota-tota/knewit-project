import os

from .settings import *  # noqa: F403


DEBUG = False

ALLOWED_HOSTS = [item.strip() for item in os.environ.get('ALLOWED_HOSTS', '').split(',') if item.strip()]
CSRF_TRUSTED_ORIGINS = [
    item.strip() for item in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if item.strip()
]
if not ALLOWED_HOSTS:
    raise RuntimeError('Для demo-профиля требуется непустой ALLOWED_HOSTS.')

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
STATIC_ROOT = BASE_DIR / 'staticfiles'  # noqa: F405

MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'HOST': os.environ.get('EMAIL_HOST', '127.0.0.1'),
        'PORT': int(os.environ.get('EMAIL_PORT', '25')),
        'USE_TLS': os.environ.get('EMAIL_USE_TLS', 'false').lower() == 'true',
        'USERNAME': os.environ.get('EMAIL_HOST_USER', ''),
        'PASSWORD': os.environ.get('EMAIL_HOST_PASSWORD', ''),
    },
}

# Для пилота один процесс Daphne; медиасервер и Egress работают отдельно.
SESSION_COOKIE_AGE = 4 * 60 * 60

"""Production settings for the college server (LAN only)."""

from .base import *  # noqa: F403
from .base import APMS_SIMILARITY_API_KEY, env, env_bool

SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = False

# Similar project ideas run once the server has an OpenRouter key (var/openrouter.key or APMS_SIMILARITY_API_KEY);
# APMS_SIMILARITY_ENABLED=false keeps them off with a key in place. Development and tests stay off.
APMS_SIMILARITY_ENABLED = env_bool("APMS_SIMILARITY_ENABLED", default=bool(APMS_SIMILARITY_API_KEY))

# Behind the reverse proxy (Architecture §41). HTTPS is optional on the LAN;
# enable secure cookies when the proxy terminates TLS.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = env_bool("APMS_HTTPS", False)
CSRF_COOKIE_SECURE = env_bool("APMS_HTTPS", False)
SECURE_SSL_REDIRECT = env_bool("APMS_HTTPS", False)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Content-hashed static file names (app.css → app.<hash>.css): a release is picked up at once,
# and Nginx may cache /static/ for a long time. Needs `collectstatic` on every release (DEPLOY.md).
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "apps.core.storage.FingerprintedStaticStorage"},
}

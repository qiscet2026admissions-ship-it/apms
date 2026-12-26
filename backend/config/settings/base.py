"""
Base settings for the Academic Project Management System.

Environment-specific modules (dev, test, prod) import from here.
Values that differ per installation are read from environment variables.
"""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(f"Environment variable {name} is required.")
    return value


def env_bool(name, default=False):
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [item.strip() for item in env(name, default).split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", "insecure-dev-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,apms.local")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Project modules (one per functional area; more are added step by step).
    "apps.core",
    "apps.accounts",
    "apps.audit",
    "apps.notifications",
    "apps.files",
    "apps.academics",
    "apps.years",
    "apps.batches",
    "apps.projects",
    "apps.saved",
    "apps.reviews",
    "apps.evaluations",
    "apps.disputes",
    "apps.results",
    "apps.achievements",
    "apps.rankings",
    "apps.submissions",
    "apps.announcements",
    "apps.feedback",
    "apps.resources",
    "apps.questions",
    "apps.stock",
    "apps.help",
    "apps.reports",
    "apps.dashboard",
    "apps.assistant",
]

AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.RestoreInProgressMiddleware",
    "apps.core.middleware.SecureCookiesMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.core.middleware.LockdownMiddleware",
    "apps.accounts.middleware.ForcePasswordChangeMiddleware",
    "apps.accounts.middleware.ChairmanPagesMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.ActionNotAllowedMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.layout",
                "apps.notifications.context_processors.notifications",
                "apps.years.context_processors.academic_context",
                "apps.announcements.context_processors.announcements",
                "apps.assistant.context_processors.assistant",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


def _database_url():
    """DATABASE_URL, or the APMS service's own login from a file that ordinary Windows accounts cannot read."""
    path = env("APMS_DATABASE_URL_FILE", "")
    return Path(path).read_text(encoding="utf-8").strip() if path else env("DATABASE_URL", required=True)


# Database — PostgreSQL in all real environments (Architecture §33).
# DATABASE_URL example: postgres://apms:secret@localhost:5432/apms
DATABASES = {
    "default": dj_database_url.parse(
        _database_url(),
        conn_max_age=60,
        conn_health_checks=True,
    )
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions — server-side, 15-minute inactivity logout (BR-31, Architecture §43).
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 15 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = env("APMS_TIME_ZONE", "Asia/Kolkata")
USE_I18N = False
USE_TZ = True

APMS_FEEDBACK_ENABLED = env_bool("APMS_FEEDBACK_ENABLED", default=False)
# Mentor and Head dashboard plan, rollout: the previous Mentor landing page stays one switch away, and
# targeted reminders can be turned off on their own. Saved entries, decisions, marks and reminder history
# are kept either way.
APMS_MENTOR_DASHBOARD_V2 = env_bool("APMS_MENTOR_DASHBOARD_V2", default=True)
APMS_TARGETED_REMINDERS = env_bool("APMS_TARGETED_REMINDERS", default=True)

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = Path(env("APMS_STATIC_ROOT", BASE_DIR / "var" / "staticfiles"))

# Protected uploads live outside the web root and are served only through
# authorised views (Architecture §36–37). Never expose this path directly.
PROTECTED_FILE_ROOT = Path(env("APMS_FILE_ROOT", BASE_DIR / "var" / "files"))
# In-app previews of Office files. The converter service picks files up from the exchange folder and leaves PDFs there;
# empty means there is no converter and Office files offer a download. Stored previews stay out of backups.
APMS_PREVIEW_EXCHANGE = env("APMS_PREVIEW_EXCHANGE", "")
APMS_PREVIEW_CACHE = Path(env("APMS_PREVIEW_CACHE", BASE_DIR / "var" / "previews"))
# Emergency lockdown (BR-329): a folder only the APMS service and Windows administrators can open. Empty turns the
# feature off.
APMS_LOCKDOWN_ROOT = env("APMS_LOCKDOWN_ROOT", "")
# Business rules, decisions and use cases searched by the assistant (decision D-08).
APMS_RULES_DIR = Path(env("APMS_RULES_DIR", BASE_DIR.parent / "analysis"))

# Assistant language model (decision D-08): an OpenAI-style chat completions endpoint.
APMS_LLM_URL = env("APMS_LLM_URL", "https://api.sarvam.ai/v1/chat/completions")
APMS_LLM_MODEL = env("APMS_LLM_MODEL", "sarvam-105b")
APMS_LLM_TIMEOUT = int(env("APMS_LLM_TIMEOUT", "60"))
_key_file = env("APMS_LLM_API_KEY_FILE", "")
APMS_LLM_API_KEY = env("APMS_LLM_API_KEY", "") or (
    Path(_key_file).read_text().strip() if _key_file and Path(_key_file).exists() else ""
)

# Project idea similarity (analysis/project-idea-similarity-plan.md). The user chose OpenRouter's free models on
# 18 Dec 2026, knowing free providers may keep what they are sent, and the same day asked for a fallback once the
# free limit is over. Off until enabled; the key never goes in the repo.
APMS_SIMILARITY_ENABLED = env_bool("APMS_SIMILARITY_ENABLED", default=False)
APMS_SIMILARITY_URL = env("APMS_SIMILARITY_URL", "https://openrouter.ai/api/v1")
APMS_SIMILARITY_MODELS = env(
    "APMS_SIMILARITY_MODELS",
    "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-31b-it:free,z-ai/glm-5.3:free@low,"
    "nvidia/nemotron-3.5-super-vl@off@crusoe",
)  # in order of preference: when one stops answering, the next one takes over. The free models share 1,000 requests
# a day; once those are used up, the paid Nemotron answers, sent only to Crusoe, which runs it at full precision (bf16).
APMS_SIMILARITY_EMBEDDER = env("APMS_SIMILARITY_EMBEDDER", "mongodb/voyage-4")  # paid: vectors have no fallback
APMS_SIMILARITY_PACE = float(env("APMS_SIMILARITY_PACE", "3.5"))  # seconds between requests: free models allow 20/min
APMS_SIMILARITY_WORKER = env_bool("APMS_SIMILARITY_WORKER", default=True)  # the reading thread in the web process
_similarity_key_file = env("APMS_SIMILARITY_API_KEY_FILE", str(BASE_DIR / "var" / "openrouter.key"))
APMS_SIMILARITY_API_KEY = env("APMS_SIMILARITY_API_KEY", "") or (
    Path(_similarity_key_file).read_text(encoding="ascii").strip()
    if _similarity_key_file and Path(_similarity_key_file).exists()
    else ""
)

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "accounts:login"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": env("APMS_LOG_LEVEL", "INFO")},
}

# Display name used in the layout.
APMS_SYSTEM_NAME = env("APMS_SYSTEM_NAME", "Academic Project Management System")
APMS_COLLEGE_NAME = env("APMS_COLLEGE_NAME", "QIS College of Engineering and Technology")
APMS_COLLEGE_SHORT = env("APMS_COLLEGE_SHORT", "QISCET")
APMS_COLLEGE_PLACE = env("APMS_COLLEGE_PLACE", "Ongole")

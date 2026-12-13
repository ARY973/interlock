"""
Django settings for Interlock.

Every deployment-specific value is read from the environment. Nothing secret,
and nothing environment-specific, is hardcoded here or committed to the repo.
"""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_list(name: str) -> list[str]:
    """Read a comma-separated environment variable into a list of trimmed strings."""
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


SECRET_KEY = os.environ["SECRET_KEY"]

DEBUG = os.environ.get("DEBUG", "False") == "True"

# Explicit hosts and origins only. '*' and CORS_ALLOW_ALL_ORIGINS were HW4
# development shortcuts; this deployment is public and permanent.
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")

# Render (and most PaaS) terminate TLS upstream and forward the original
# scheme. Without this Django believes every request is http, and the admin
# login fails its CSRF origin check against an https Origin header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
def _csrf_origin(host: str) -> str:
    """
    Django's ALLOWED_HOSTS uses a leading dot for "this domain and any
    subdomain"; CSRF_TRUSTED_ORIGINS wants an explicit scheme and a literal
    asterisk. '.onrender.com' therefore has to become
    'https://*.onrender.com', not 'https://.onrender.com', which Django
    rejects at startup.
    """
    return f"https://*{host}" if host.startswith(".") else f"https://{host}"


CSRF_TRUSTED_ORIGINS = [
    _csrf_origin(host)
    for host in ALLOWED_HOSTS
    if host not in ("localhost", "127.0.0.1")
]

# Shared secret for every write. Reads stay open; see governance/permissions.py.
INTERLOCK_API_KEY = os.environ.get("INTERLOCK_API_KEY", "")

# How long a held action waits for a human before it expires. Long enough to
# talk through, short enough that a hold nobody answered clears itself rather
# than wedging an agent for the rest of the day. The runner's own ceiling
# (AgentWorker.HOLD_WAIT_SECONDS) must stay strictly above this, so that the
# server is always the thing that decides a hold has expired.
INTERLOCK_HOLD_TIMEOUT_SECONDS = int(
    os.environ.get("INTERLOCK_HOLD_TIMEOUT_SECONDS", "300")
)

# The console sends the operator key as a custom request header, and
# django-cors-headers permits only a fixed default set. Without this the
# browser's preflight rejects every write from a cross-origin deployment —
# and local development, being same-origin, would never reveal it.
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-interlock-key")

# Production hardening. All of it is off in development, where there is no TLS
# to redirect to and a secure-only cookie would simply never be sent.
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
# One year. Deliberately without preload or includeSubDomains: this runs on a
# shared onrender.com subdomain, and those directives reach further than this
# deployment has any business reaching.
SECURE_HSTS_SECONDS = 0 if DEBUG else 31_536_000

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "governance",
]

MIDDLEWARE = [
    # CorsMiddleware must precede SecurityMiddleware so preflight responses
    # carry CORS headers even when a redirect or security check short-circuits.
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "interlock.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "interlock.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default=os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
        conn_max_age=600,
        conn_health_checks=True,
    )
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# The manifest storage requires collectstatic to have run, which is true in
# production (build.sh) and not true in local development.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}
WHITENOISE_AUTOREFRESH = DEBUG

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "governance.permissions.ReadOnlyOrOperatorKey",
    ],
    # The browsable API is a pleasant way to read the API in development. In
    # production it turns every destructive endpoint into a clickable form, so
    # it is served only when DEBUG is on.
    "DEFAULT_RENDERER_CLASSES": (
        [
            "rest_framework.renderers.JSONRenderer",
            "rest_framework.renderers.BrowsableAPIRenderer",
        ]
        if DEBUG
        else ["rest_framework.renderers.JSONRenderer"]
    ),
}

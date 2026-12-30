"""Settings. Values that differ between machines come from the environment or a .env file."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Set {name} in the environment or in .env")
    return value


def env_list(name):
    return [item.strip() for item in env(name, "").split(",") if item.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
if DEBUG and set(ALLOWED_HOSTS) - {"localhost", "127.0.0.1", "[::1]"}:
    raise ImproperlyConfigured(
        "DJANGO_DEBUG=true is only for your own computer, because its error pages show patient data and settings. "
        "Set DJANGO_DEBUG=false, or leave only localhost and 127.0.0.1 in DJANGO_ALLOWED_HOSTS."
    )
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
CORS_ALLOWED_ORIGINS = env_list("DJANGO_CORS_ORIGINS")  # websites whose pages may call the API
BEHIND_PROXY = env("DJANGO_BEHIND_PROXY", "false").lower() == "true"
TOKEN_HOURS = int(env("DJANGO_TOKEN_HOURS", "12"))  # how long an API login lasts

# Mothers log in with a code sent to their phone. The backend is a function: see accounts/sms.py.
# With an mNotify key, codes are really sent. Without one they are printed in the terminal, but only while developing.
MNOTIFY_API_KEY = env("MNOTIFY_API_KEY", "").strip()
MNOTIFY_SENDER = env("MNOTIFY_SENDER", "").strip()
if MNOTIFY_API_KEY and not 1 <= len(MNOTIFY_SENDER) <= 11:
    raise ImproperlyConfigured("Set MNOTIFY_SENDER to your approved OTP sender ID (at most 11 characters).")
SMS_BACKEND = env("SMS_BACKEND", "") or (
    "accounts.sms.mnotify" if MNOTIFY_API_KEY else "accounts.sms.console" if DEBUG else ""
)
CODE_SECONDS = 120
STAFF_CODE_SECONDS = 600  # longer, because they also think of a password
MOTHER_TOKEN_DAYS = int(env("DJANGO_MOTHER_TOKEN_DAYS", "7"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
    "drf_spectacular",
    "antenatal",
    "accounts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "accounts.middleware.NoStoreMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.audit.AuditMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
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

# MySQL or PostgreSQL when DB_NAME is set. Without it, a local SQLite file, allowed only while developing.
DB_ENGINES = {
    "mysql": {"ENGINE": "django.db.backends.mysql", "OPTIONS": {"charset": "utf8mb4"}},
    "postgresql": {"ENGINE": "django.db.backends.postgresql"},
}
if env("DB_NAME", ""):
    engine = env("DB_ENGINE", "mysql").lower()
    if engine not in DB_ENGINES:
        raise ImproperlyConfigured("DB_ENGINE must be mysql or postgresql.")
    DATABASES = {
        "default": {
            **DB_ENGINES[engine],
            "NAME": env("DB_NAME"),
            "USER": env("DB_USER", ""),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", ""),
            "PORT": env("DB_PORT", ""),
        }
    }
elif DEBUG:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    raise ImproperlyConfigured("Set DB_NAME. SQLite is only used when DJANGO_DEBUG is true.")

# A record and its audit entry are saved together or not at all
DATABASES["default"]["ATOMIC_REQUESTS"] = True

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

# Counts logins and codes, see accounts/devices.py. With room enough, or a flood of made-up names pushes out real counts
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "OPTIONS": {"MAX_ENTRIES": 200_000}}
}

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Accra"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if BEHIND_PROXY else None
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Browsers remember to use https for this long. Raise it (a year is 31536000) once https works everywhere.
    SECURE_HSTS_SECONDS = int(env("DJANGO_HSTS_SECONDS", "3600"))

    # The app serves its own static files, after `collectstatic`
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
    }
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"plain": {"format": "{asctime} {levelname} {name} {message}", "style": "{"}},
        "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
        "root": {"handlers": ["console"], "level": "INFO"},
    }

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.ExpiringTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_METADATA_CLASS": "antenatal.api.metadata.Metadata",
    "DEFAULT_PERMISSION_CLASSES": ["antenatal.api.permissions.ModelPermissions"],
    # No browsable pages: their filters list the names of all mothers
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {
        "login": "10/min",
        # Phone networks put many mothers behind one address, so the limits per address are loose
        "code_request": "30/min",
        "code_login": "30/min",
        # For each number and browser, see accounts/devices.py
        "code_per_number": "5/hour",
        "code_per_number_day": "20/day",
        "open_record": "20/hour",  # for each person, so that nobody can try numbers to see who is pregnant
    },
    # Proxies in front of Django. With 0, X-Forwarded-For is ignored, since anyone can fake it to dodge the limit.
    "NUM_PROXIES": int(env("DJANGO_PROXY_COUNT", "1")) if BEHIND_PROXY else 0,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Digital Antenatal API",
    "DESCRIPTION": "Antenatal records from registration of the pregnancy up to the birth.",
    "VERSION": "1.0.0",
    "ENUM_NAME_OVERRIDES": {"UrineLevelEnum": "antenatal.models.visits.UrineLevel"},
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
    "SERVE_AUTHENTICATION": ["rest_framework.authentication.SessionAuthentication"],
}

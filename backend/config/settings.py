import os

import dj_database_url

DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("dev-only" if DEBUG else "")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
if render_host := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(render_host)
CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "")

INSTALLED_APPS = ["corsheaders", "rest_framework", "api"]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
USE_TZ = True
TIME_ZONE = "UTC"

DATABASES = {}
if DATABASE_URL := os.environ.get("DATABASE_URL"):
    DATABASES["default"] = dj_database_url.parse(
        DATABASE_URL, conn_max_age=300, conn_health_checks=True
    )


def memory_cache(name, max_entries):
    return {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": name,
        "OPTIONS": {"MAX_ENTRIES": max_entries},
    }


CACHES = {
    # Request counts for throttling, and place searches.
    "default": memory_cache("default", 2_000),
    # Plans, which the heatmap needs later. In Postgres they survive a restart.
    "plans": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "plan_cache",
        "OPTIONS": {"MAX_ENTRIES": 1_000},
    }
    if DATABASE_URL
    else memory_cache("plans", 200),
    # Losing these only costs a refetch, so they stay in fast local memory.
    "routes": memory_cache("routes", 50),
    "weather": memory_cache("weather", 10_000),
}

REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "api.errors.error_response",
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_RATES": {"plans": "20/min", "geocode": "120/min"},
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    # httpx logs full URLs, which would include an API key.
    "loggers": {"httpx": {"level": "WARNING"}},
}

import re
from pathlib import Path

import sentry_sdk
from guestcache.presets import DJANGO_CAST
from sentry_sdk.integrations.django import DjangoIntegration

from .base import *  # noqa
from .base import env

# Use django-cast's custom web-component player in production.
CAST_AUDIO_PLAYER = "custom"

# Keep one player alive across internal navigation and show play actions on
# overview cards, with transcript/chapter panels attached to the dock.
PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = True

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env("DJANGO_SECRET_KEY")
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=[
        "localhost",
        "python-podcast.com",
        "python-podcast.de",
        "pythonpodcast.de",
        "www.python-podcast.com",
        "www.python-podcast.de",
        "www.pythonpodcast.de",
    ],
)

# DATABASES
# ------------------------------------------------------------------------------
DATABASES["default"] = env.db("DATABASE_URL")  # noqa F405
DATABASES["default"]["ATOMIC_REQUESTS"] = False  # noqa F405
DATABASES["default"].setdefault("OPTIONS", {}).update(POSTGRES_OPTIONS)  # noqa F405
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)  # noqa F405
# Reconnect before reusing a connection closed by a PostgreSQL restart.
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True  # noqa F405

# CACHES
# ------------------------------------------------------------------------------
# The default cache holds short-lived data that must not be culled early: the
# rate-limit counters of allauth, the comment throttle of django-cast,
# its feed responses and code-block HTML. Django's default of
# 300 entries made every cull (a random third of the files) drop live
# counters, so it keeps 10,000 entries as homepage does. Wagtail renditions
# get their own alias and directory: page views create one entry per image and
# filter, and they would otherwise fill the default cache. The file cache only
# counts and culls the files of its own directory, so the subdirectory keeps
# the two apart.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": env("DJANGO_CACHE_LOCATION"),
        "TIMEOUT": 600,
        "OPTIONS": {"MAX_ENTRIES": 10000},
    },
    "renditions": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": str(Path(env("DJANGO_CACHE_LOCATION")) / "renditions"),
        "TIMEOUT": 600,
        "OPTIONS": {"MAX_ENTRIES": 10000},
    },
}

# All workers share one host. Keep per-user audio/video locks only while
# processing the upload so a failed attempt can be retried immediately.
CAST_MEDIA_UPLOAD_LOCK_DIR = str(Path(env("DJANGO_CACHE_LOCATION")) / "upload-locks")

# django-indieweb rate-limit client keys. Traefik is the only reverse proxy and
# appends the client address, so the last X-Forwarded-For entry is the client;
# earlier entries are client-controlled. Same knob as REST_FRAMEWORK["NUM_PROXIES"].
# Local and test settings keep the library default 0 (REMOTE_ADDR).
INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS = env.int("DJANGO_NUM_PROXIES", default=1)

# allauth rate limits (login, failed logins, password reset, also used for the
# Wagtail admin password reset) key on the client address. Without this every
# request counts against Traefik's 127.0.0.1, so one client could lock every
# editor out. Same knob and trust rule as above; see docs/login_rate_limits.rst.
ALLAUTH_TRUSTED_PROXY_COUNT = env.int("DJANGO_NUM_PROXIES", default=1)

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-proxy-ssl-header
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-ssl-redirect
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-secure
SESSION_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-httponly
SESSION_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-secure
CSRF_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-httponly
CSRF_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/topics/security/#ssl-https
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-seconds
# HSTS: 180 days with includeSubDomains, matching the Traefik headers middleware
# (ops-library wagtail_deploy). No preload by default: preloading is an owner
# decision that is slow to undo. See docs/deploy.rst for the upgrade path.
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=15552000)
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-include-subdomains
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=True)
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-preload
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
# https://docs.djangoproject.com/en/dev/ref/middleware/#x-content-type-options-nosniff
SECURE_CONTENT_TYPE_NOSNIFF = env.bool("DJANGO_SECURE_CONTENT_TYPE_NOSNIFF", default=True)
# https://docs.djangoproject.com/en/dev/ref/settings/#x-frame-options
X_FRAME_OPTIONS = "DENY"

# STATIC
# ------------------------
STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES[0]["OPTIONS"]["loaders"] = [  # noqa F405
    (
        "django.template.loaders.cached.Loader",
        [
            "django.template.loaders.filesystem.Loader",
            "django.template.loaders.app_directories.Loader",
        ],
    ),
]

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#default-from-email
DEFAULT_FROM_EMAIL = env("DJANGO_DEFAULT_FROM_EMAIL", default="Python Podcast <noreply@mg.python-podcast.de>")
# https://docs.djangoproject.com/en/dev/ref/settings/#server-email
SERVER_EMAIL = env("DJANGO_SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-subject-prefix
EMAIL_SUBJECT_PREFIX = env("DJANGO_EMAIL_SUBJECT_PREFIX", default="[Python Podcast]")

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL regex.
ADMIN_URL = env("DJANGO_ADMIN_URL")
# Links in Wagtail's emails (password reset, workflow and comment notifications).
WAGTAILADMIN_BASE_URL = "https://python-podcast.de"

# Anymail (Mailgun)
# ------------------------------------------------------------------------------
# https://anymail.readthedocs.io/en/stable/installation/#installing-anymail
INSTALLED_APPS += ["anymail"]  # noqa F405
EMAIL_BACKEND = "anymail.backends.mailgun.EmailBackend"
# https://anymail.readthedocs.io/en/stable/installation/#anymail-settings-reference
ANYMAIL = {
    "MAILGUN_API_KEY": env("MAILGUN_API_KEY"),
    "MAILGUN_SENDER_DOMAIN": env("MAILGUN_DOMAIN"),
    # Optional override pointing at the self-hosted mailgun-relay
    # (https://mailgun.home.xn--wersdrfer-47a.de/v3). Empty / unset falls
    # back to Anymail's default https://api.mailgun.net/v3.
    "MAILGUN_API_URL": env("MAILGUN_API_URL", default="https://api.mailgun.net/v3"),
    # Seconds to connect and to wait for an answer (default: 30 each). Error mails
    # and password resets are sent while a visitor waits.
    "REQUESTS_TIMEOUT": (3, 10),
}

# Gunicorn
# ------------------------------------------------------------------------------
INSTALLED_APPS += ["gunicorn"]  # noqa F405

# WhiteNoise
# ------------------------------------------------------------------------------
# https://whitenoise.readthedocs.io/en/latest/django.html#enable-whitenoise
# Exactly once, directly after SecurityMiddleware: static responses get its
# headers (nosniff, Referrer-Policy, COOP) and the HTTPS redirect, and WhiteNoise
# answers before the CSP middleware (docs/csp.rst).
MIDDLEWARE.insert(  # noqa F405
    MIDDLEWARE.index("django.middleware.security.SecurityMiddleware") + 1,  # noqa F405
    "whitenoise.middleware.WhiteNoiseMiddleware",
)

# Sentry Configuration
SENTRY_DSN = env("SENTRY_DSN")
sentry_sdk.init(
    dsn=SENTRY_DSN,
    integrations=[DjangoIntegration()],
    # Set traces_sample_rate to 1.0 to capture 100%
    # of transactions for performance monitoring.
    # We recommend adjusting this value in production,
    traces_sample_rate=0.01,
    # Do not send visitor IPs, user identities, cookies or request bodies to
    # Sentry. Error reports keep stack traces and the request URL only.
    send_default_pii=False,
    max_request_body_size="never",
    # By default the SDK will try to use the SENTRY_RELEASE
    # environment variable, or infer a git commit
    # SHA as release, however you may want to set
    # something more human-readable.
    # release="myapp@1.0.0",
    #
    # Profile 1% of the sampled transactions.
    profiles_sample_rate=0.01,
)

# LOGGING
# ------------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "root": {
        "level": "WARNING",
        "handlers": ["console"],
    },
    "formatters": {
        "verbose": {
            # Failed requests without their path, which can carry a secret.
            "class": "python_podcast.core.log_format.RequestFormatter",
            "format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s",
        },
    },
    "handlers": {
        "console": {"level": "DEBUG", "class": "logging.StreamHandler", "formatter": "verbose"},
        # Replaces Django's handler, whose mails list the whole request.
        "mail_admins": {"level": "ERROR", "class": "python_podcast.core.error_mail.PrivateAdminEmailHandler"},
    },
    "loggers": {
        "django": {"level": "INFO", "handlers": ["mail_admins"]},
        "django.db.backends": {
            "level": "ERROR",
            "handlers": ["console"],
            "propagate": False,
        },
        "django.security.DisallowedHost": {
            "level": "ERROR",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}

# Vite
DJANGO_VITE = {
    "cast_vue": {
        "dev_mode": False,
        "static_url_prefix": "cast_vue/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_vue").path("manifest.json"),
    },
    "cast_react": {
        "dev_mode": False,
        "static_url_prefix": "cast_react/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_react").path("manifest.json"),
    },
    "cast_svelte": {
        "dev_mode": False,
        "static_url_prefix": "cast_svelte/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_svelte").path("manifest.json"),
    },
    "cast-bootstrap5": {
        "dev_mode": False,
        "static_url_prefix": "cast_bootstrap5/vite/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast_bootstrap5").path("vite").path("manifest.json"),
    },
    "cast": {
        "dev_mode": False,
        "static_url_prefix": "cast/vite/",
        "manifest_path": ROOT_DIR.path("staticfiles").path("cast").path("vite").path("manifest.json"),
    },
}

# Files with a checksum in their name may stay in browsers for good: those that
# collectstatic names (app.0123456789ab.js) and those of Vite (app-D1luG-s1.js),
# which scripts and styles load by Vite's name. This setting replaces WhiteNoise's
# own test, which knows the first kind only (docs/documents.rst).
_VITE_DIRECTORIES = "|".join(re.escape(app["static_url_prefix"]) for app in DJANGO_VITE.values())
WHITENOISE_IMMUTABLE_FILE_TEST = (
    r"\.[0-9a-f]{12}\.[^/.]+$"
    rf"|^{re.escape(STATIC_URL)}(?:{_VITE_DIRECTORIES})[^/]+-[\w-]{{8}}\.(?:css|js|woff2)$"  # noqa F405
)

# Pages for guests from memory (docs/guest_pages.rst)
# ------------------------------------------------------------------------------
# DJANGO_GUESTCACHE=False and a restart is the way back: every page is then
# rendered for its visitor. The database triggers of the cache stay unused.
#
# The rules for forms hold with and without the cache, because visitors still have
# pages from it open when it is switched off: these carry no CSRF token, and a
# comment form holds the time when it was rendered. It has to live longer than a
# page is kept (four hours) plus the time somebody reads it. Django's default is two hours.
MIDDLEWARE[MIDDLEWARE.index("django.middleware.csrf.CsrfViewMiddleware")] = "guestcache.csrf.GuestCsrf"  # noqa F405
COMMENTS_TIMEOUT = 24 * 60 * 60
if env.bool("DJANGO_GUESTCACHE", default=True):
    INSTALLED_APPS += ["guestcache"]  # noqa F405
    # Before everything that looks at the visitor.
    MIDDLEWARE.insert(  # noqa F405
        MIDDLEWARE.index("django.middleware.csp.ContentSecurityPolicyMiddleware"),  # noqa F405
        "guestcache.middleware.GuestCache",
    )
    TEMPLATES[0]["OPTIONS"]["context_processors"].append("guestcache.csrf.no_token")  # noqa F405
    GUESTCACHE = {
        **DJANGO_CAST,
        "VIEWS": DJANGO_CAST["VIEWS"] | {"about", "dsgvo", "impressum"},
        # The persistent player loads pages with this header; nothing on the server reads it.
        "IGNORED_HEADERS": DJANGO_CAST["IGNORED_HEADERS"] | {"HTTP_X_CAST_ENHANCED_NAV"},
        # Strangers write some of these tables, and no page shows them.
        "IGNORED_TABLES": DJANGO_CAST["IGNORED_TABLES"] | {"indieweb_*"},
    }
    # django-cast's own feed cache of five minutes would hand on outdated feeds.
    CACHES["feeds"] = {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}
    CACHE_MIDDLEWARE_ALIAS = "feeds"
    # Hits and misses, every quarter of an hour from each process.
    LOGGING["loggers"]["guestcache"] = {"level": "INFO"}

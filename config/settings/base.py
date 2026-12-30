"""
Base settings to build other settings files upon.
"""

import environ
from botocore.config import Config as BotocoreConfig
from cast_bootstrap5.csp import COLOR_MODE_SCRIPT_HASH
from cast_svelte.csp import COLOR_SCHEME_SCRIPT_HASH
from cast_vue.csp import COLOR_SCHEME_SCRIPT_HASH as VUE_COLOR_SCHEME_SCRIPT_HASH
from django.utils.csp import CSP

ROOT_DIR = environ.Path(__file__) - 3  # (python_podcast/config/settings/base.py - 3 = python_podcast/)
APPS_DIR = ROOT_DIR.path("python_podcast")

env = environ.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=True)

if READ_DOT_ENV_FILE:
    # Operating System Environment variables have precedence over variables defined in the .env file,
    # that is to say variables from the .env files will only be used if not defined
    # as environment variables.
    env_file = str(ROOT_DIR.path(".env"))
    env.read_env(env_file)
    print("The .env file has been loaded. See base.py for more information")

# APPS
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.postgres",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # 'django.contrib.humanize', # Handy template tags
    "django.contrib.admin",
    "django.contrib.sitemaps",
]
THIRD_PARTY_APPS = [
    "crispy_forms",  # Form layouts
    "crispy_bootstrap5",
    "allauth",  # registration
    "allauth.account",  # registration
    "allauth.socialaccount",  # registration
    "django_tasks",
    "django_tasks_db",
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",  # filter posts
    "django_extensions",  # shell_plus etc
    "indieweb",  # indieauth etc
    "cast.comments.apps.CastCommentsConfig",  # must be before django_comments
    "threadedcomments",
    "django_comments",
    "storages",  # store media on s3
    "wagtail.contrib.forms",
    "wagtail.contrib.settings",
    "wagtail.contrib.redirects",
    "wagtail.contrib.sitemaps",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    "django_vite",  # required for vue theme
    "cast_bootstrap5.apps.CastBootstrap5Config",  # bootstrap5 theme for django-cast
    "cast_vue.apps.CastVueConfig",  # vue theme for django-cast
    "cast_react.apps.CastReactConfig",  # react theme for django-cast
    "cast_svelte.apps.CastSvelteConfig",  # cast_svelte theme
    "cast",  # blog/podcast package
    # After cast: its translations must not replace those of the other themes ("Hosts und Gäste").
    "cast_webcomponents.apps.CastWebcomponentsConfig",  # cast_webcomponents theme
]
LOCAL_APPS = [
    "python_podcast.users.apps.UsersAppConfig",
    "python_podcast.fedi.apps.FediConfig",
    "python_podcast.pp.apps.PythonPodcastConfig",  # python podcast theme
    # Your stuff: custom apps go here
]
# https://docs.djangoproject.com/en/dev/ref/settings/#installed-apps
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# MIDDLEWARE
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#middleware
MIDDLEWARE = [
    "python_podcast.core.webmention_discovery.WebmentionDiscoveryMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Content-Security-Policy-Report-Only (SECURE_CSP_REPORT_ONLY below)
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

# MIGRATIONS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#migration-modules
MIGRATION_MODULES = {"sites": "python_podcast.contrib.sites.migrations"}

# DEBUG
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = env.bool("DJANGO_DEBUG", False)

# FIXTURE CONFIGURATION
# ------------------------------------------------------------------------------
# See: https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-FIXTURE_DIRS
FIXTURE_DIRS = (str(APPS_DIR.path("fixtures")),)

# EMAIL CONFIGURATION
# ------------------------------------------------------------------------------
EMAIL_BACKEND = env("DJANGO_EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL.
ADMIN_URL = "admin/"
# Path of the Wagtail admin.
CMS_URL = "cms/"
# https://docs.djangoproject.com/en/dev/ref/settings/#admins
ADMINS = [
    ("""Jochen Wersdörfer""", "jochen-pythonpodcast@wersdoerfer.de"),
    ("""Dominik Geldmacher""", "geldmacher@soila.de"),
]
# https://docs.djangoproject.com/en/dev/ref/settings/#managers
MANAGERS = ADMINS

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres:///python_podcast"),
    "legacy": env.db("LEGACY_DATABASE_URL", default="postgres:///python_podcast_legacy"),
}
# Requests are not wrapped in a transaction: code that needs one opens it itself.
# Every 404 would roll back, and psycopg then drops all prepared statements.
DATABASES["default"]["ATOMIC_REQUESTS"] = False
# PostgreSQL plans a query on every run unless its statement is prepared, and for these
# short queries planning often takes longer than running them. Prepare what a connection
# runs for the third time, so that PostgreSQL can keep the plan (docs/deploy.rst, "Database Connections").
POSTGRES_OPTIONS = {"server_side_binding": True, "prepare_threshold": 2}
if DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql":
    DATABASES["default"].setdefault("OPTIONS", {}).update(POSTGRES_OPTIONS)

TASKS = {
    "default": {
        "BACKEND": "django_tasks.backends.immediate.ImmediateBackend",
    },
    "cast_transcripts": {
        "BACKEND": "django_tasks_db.DatabaseBackend",
    },
}
# Newsletter confirmation mails and mailings run on the transcript worker
# (python-podcast-db-worker), so signups do not wait for the mail server.
CAST_NEWSLETTER_TASK_BACKEND = "cast_transcripts"
# The image sizes of a published episode and of a replaced image, so publishing and
# saving do not wait for them.
CAST_RENDITION_TASK_BACKEND = "cast_transcripts"
# With an address and a key, a separate service (Mediahelm) makes the image sizes and converts
# videos, and this worker only sends and fetches the files. Both empty: the site makes image
# sizes itself, and videos stay as they were uploaded (docs/deploy.rst, "Conversion Service").
CAST_MEDIAHELM_API_BASE = env("CAST_MEDIAHELM_API_BASE", default="")
CAST_MEDIAHELM_API_KEY = env("CAST_MEDIAHELM_API_KEY", default="")

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
# Local time zone. Choices are
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# though not all of them may be available with every OS.
# In Windows, this must be set to your system time zone.
TIME_ZONE = "Europe/Berlin"

# https://docs.djangoproject.com/en/dev/ref/settings/#language-code
LANGUAGE_CODE = "de-DE"

# https://docs.djangoproject.com/en/dev/ref/settings/#site-id
SITE_ID = 1

# https://docs.djangoproject.com/en/dev/ref/settings/#use-i18n
USE_I18N = True

# https://docs.djangoproject.com/en/dev/ref/settings/#use-tz
USE_TZ = True

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES = [
    {
        # https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # https://docs.djangoproject.com/en/dev/ref/settings/#template-dirs
        "DIRS": [
            str(APPS_DIR.path("templates")),
        ],
        "OPTIONS": {
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-debug
            "debug": DEBUG,
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-loaders
            # https://docs.djangoproject.com/en/dev/ref/templates/api/#loader-types
            "loaders": [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-context-processors
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "cast.context_processors.site_template_base_dir",
                "python_podcast.pp.context_processors.default_follow_links",
                "python_podcast.pp.context_processors.persistent_audio_player",
            ],
        },
    },
]

# STATIC
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#static-root
STATIC_ROOT = str(ROOT_DIR("staticfiles"))
# https://docs.djangoproject.com/en/dev/ref/settings/#static-url
STATIC_URL = "/static/"
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [
    str(APPS_DIR.path("static")),
]
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-root
MEDIA_ROOT = str(APPS_DIR("media"))

# URLS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#root-urlconf
ROOT_URLCONF = "config.urls"
# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = [
    # https://docs.djangoproject.com/en/dev/topics/auth/passwords/#using-argon2-with-django
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.BCryptPasswordHasher",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# AUTHENTICATION
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#authentication-backends
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-user-model
AUTH_USER_MODEL = "users.User"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-redirect-url
LOGIN_REDIRECT_URL = "users:redirect"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-url
LOGIN_URL = "account_login"

# django-allauth
# ------------------------------------------------------------------------------
ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", False)
# https://docs.allauth.org/en/latest/account/configuration.html
# Log in by username; signup asks for email, username and the password twice.
# Same behaviour as the former ACCOUNT_AUTHENTICATION_METHOD = "username" and
# ACCOUNT_EMAIL_REQUIRED = True, which allauth 65 deprecates.
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# https://django-allauth.readthedocs.io/en/latest/configuration.html
ACCOUNT_ADAPTER = "python_podcast.users.adapters.AccountAdapter"
# https://django-allauth.readthedocs.io/en/latest/configuration.html
SOCIALACCOUNT_ADAPTER = "python_podcast.users.adapters.SocialAccountAdapter"

# Your stuff...
# ------------------------------------------------------------------------------

# REST
REST_FRAMEWORK = {
    # Use Django's standard django.contrib.auth permissions,
    # or allow read-only access for unauthenticated users.
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ),
    # Traefik is the only reverse proxy, so the client address is the last
    # X-Forwarded-For entry. Earlier entries are client-controlled.
    "NUM_PROXIES": env.int("DJANGO_NUM_PROXIES", default=1),
}

# STORAGE CONFIGURATION
# ------------------------------------------------------------------------------

AWS_ACCESS_KEY_ID = env("DJANGO_AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = env("DJANGO_AWS_SECRET_ACCESS_KEY")
AWS_STORAGE_BUCKET_NAME = env("DJANGO_AWS_STORAGE_BUCKET_NAME")
AWS_AUTO_CREATE_BUCKET = True
AWS_QUERYSTRING_AUTH = False
AWS_S3_REGION_NAME = "eu-central-1"
AWS_S3_SIGNATURE_VERSION = "s3v4"
AWS_S3_FILE_OVERWRITE = True
AWS_S3_CUSTOM_DOMAIN = env("CLOUDFRONT_DOMAIN")

# Requests wait for S3, so give up soon instead of after five times 60 seconds. The read
# timeout counts while nothing arrives, not for a whole transfer. django-storages
# ignores its own signature setting next to this one.
AWS_S3_CLIENT_CONFIG = BotocoreConfig(
    connect_timeout=2,
    read_timeout=10,
    retries={"total_max_attempts": 2, "mode": "standard"},
    signature_version=AWS_S3_SIGNATURE_VERSION,
)

# Cache public media for one week. django-storages 1.14 reads object metadata
# from AWS_S3_OBJECT_PARAMETERS; the old AWS_HEADERS setting is no longer used.
AWS_EXPIRY = 60 * 60 * 24 * 7
control = "max-age=%d, s-maxage=%d, must-revalidate" % (AWS_EXPIRY, AWS_EXPIRY)
AWS_S3_OBJECT_PARAMETERS = {"CacheControl": control}

# Backends must live outside config.settings: Django imports them by dotted
# path at runtime, and importing a settings module there re-runs its
# assignments (local.py, for example, turns on template debug).
STORAGES = {
    "default": {"BACKEND": "python_podcast.core.storage.CustomS3Boto3Storage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "production": {"BACKEND": "python_podcast.core.storage.CustomS3Boto3Storage"},
    # Published transcript artifacts (Podlove/WebVTT/DOTe) are intentionally
    # public for this podcast: feeds link to Django transcript endpoints and the
    # underlying objects already live in the public media bucket.
    "cast_public_transcripts": {"BACKEND": "python_podcast.core.storage.CustomS3Boto3Storage"},
    # Private, non-public-served storage for django-cast contributor voice
    # references and the known-speaker suggestion sidecar. These must never be
    # publicly reachable, so they live on the server filesystem (not the public
    # S3 media bucket) and are read server-side only.
    "cast_voice_references": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": ROOT_DIR.path("private_media").path("cast_voice_references"),
        },
    },
}
MEDIA_URL = f"https://{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com/"

CAST_POST_BODY_BLOCKS = {
    "detail": [
        "python_podcast.pp.show_notes.blocks.sponsor_block",
        "python_podcast.pp.show_notes.blocks.link_list_block",
        "python_podcast.pp.show_notes.blocks.heading_block",
    ],
}


# Comments
COMMENTS_APP = "cast.comments"
FLUENT_COMMENTS_EXCLUDE_FIELDS = ("url", "title")
CAST_COMMENTS_ENABLED = True
# needed to set via env because analytics cron breaks on cast.moderation
FLUENT_COMMENTS_DEFAULT_MODERATOR = env("FLUENT_COMMENTS_DEFAULT_MODERATOR", default="cast.moderation.Moderator")

# Voxhelm transcription: poll timeout in seconds for full-episode diarization
# jobs, raising django-cast's 900s default. See docs/deploy.rst.
CAST_VOXHELM_POLL_TIMEOUT = env.float("CAST_VOXHELM_POLL_TIMEOUT", default=6 * 60 * 60)

# <itunes:summary> repeats <description>; with long show notes it was 44% of
# the raw podcast feed. Apple Podcasts reads <description>.
CAST_FEED_ITUNES_SUMMARY = False

# Persistent audio player (staging proof). When True, the `pp` theme renders a
# single live <cast-audio-player> outside the #paging-area swap boundary and
# progressively enhances internal navigation so playback survives page changes.
# Episode pages then publish a sanitized payload + an inert "play this episode"
# action instead of an in-body live player. OFF by default; enabled on staging
# only. See backlog/2026-06-08-persistent-player-staging.md (in django-cast).
PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = env.bool("PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER", default=False)

# "Post photos" of django-cast, a page of the CMS that makes a post of many photos,
# and its button in galleries. Off until it has been tried on a phone.
CAST_POST_PHOTOS = False

CAST_FOLLOW_LINKS = {
    "mastodon": "https://fedi.python-podcast.de/@show",
    "linkedin": "https://www.linkedin.com/company/105560994/",
    "apple_podcasts": "https://podcasts.apple.com/de/podcast/python-podcast/id1445331513",
    "spotify": "https://open.spotify.com/show/5AvPhPaP1ZNSjNUXY3Gf6M",
    "youtube": "https://www.youtube.com/@pythonpodcast4617",
}

# Default auto primary key field (Django 3.2)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Analytics import requests are bigger than default
DATA_UPLOAD_MAX_MEMORY_SIZE = 26214400  # c.a. 25MB

# Wagtail settings

WAGTAIL_SITE_NAME = "python-podcast"
WAGTAILIMAGES_MAX_UPLOAD_SIZE = 30 * 1024 * 1024
# Wagtail puts this in front of the links in its emails: scheme and host of the
# site, without a path or a trailing slash.
WAGTAILADMIN_BASE_URL = "http://localhost:8000"
# Documents are served from the media origin, so only formats a browser does
# not run as a page there: no .html, .svg, .xml or .js (docs/documents.rst).
WAGTAILDOCS_EXTENSIONS = [
    "csv",
    "docx",
    "epub",
    "key",
    "odp",
    "ods",
    "odt",
    "pdf",
    "pptx",
    "rtf",
    "txt",
    "xlsx",
    "zip",
]
# Keeps the bulk upload forms working with the allowlist (docs/documents.rst).
WAGTAILDOCS_DOCUMENT_FORM_BASE = "python_podcast.core.document_forms.DocumentForm"

WAGTAILADMIN_RICH_TEXT_EDITORS = {
    "default": {
        "WIDGET": "wagtail.admin.rich_text.DraftailRichTextArea",
        "OPTIONS": {
            "features": [
                "bold",
                "italic",
                "h2",
                "h3",
                "h4",
                "ol",
                "ul",
                "hr",
                "blockquote",
                "link",
                "document-link",
                "code",
            ]
        },
    },
}

# Disable wagtail post_delete_file_cleanup signal to avoid deleting files from S3
DELETE_WAGTAIL_IMAGES = False

# image compression settings
WAGTAILIMAGES_AVIF_QUALITY = 60
WAGTAILIMAGES_JPEG_QUALITY = 70

# crispy forms settings
CRISPY_TEMPLATE_PACK = "bootstrap5"
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"

# view handling csrf failures
CSRF_FAILURE_VIEW = "cast.views.defaults.csrf_failure"

# Themes
CAST_CUSTOM_THEMES = [
    ("vue", "Vue.js"),
    ("bootstrap5", "Bootstrap 5"),
    ("react", "React"),
    ("webcomponents", "Web Components"),
    ("svelte", "Svelte"),
    ("pp", "Python Podcast"),
]

CAST_PODLOVE_PLAYER_THEMES = {
    "bootstrap5": {
        "light": {
            "tokens": {
                "brand": "#7c3aed",
                "brandDark": "#6d28d9",
                "brandDarkest": "#4c1d95",
                "brandLightest": "#ede9fe",
                "shadeDark": "#6c757d",
                "shadeBase": "#6c757d",
                "contrast": "#212529",
                "alt": "#ffffff",
            }
        },
        "dark": {
            "tokens": {
                "brand": "#a78bfa",
                "brandDark": "#8b5cf6",
                "brandDarkest": "#1e1640",
                "brandLightest": "#1e1640",
                "shadeDark": "#94a3b8",
                "shadeBase": "#94a3b8",
                "contrast": "#f8fafc",
                "alt": "#1e293b",
            }
        },
    }
}

# Receive and verify in the existing database worker; never publish mentions.
INDIEWEB_WEBMENTION_ENQUEUE = "python_podcast.core.webmention_tasks.enqueue_webmention"
INDIEWEB_RATE_LIMITS = {
    "webmention": {"limit": 60, "window": 300},
    "webmention_status": {"limit": 120, "window": 300},
}
# Status-token holders see verification status only, without submitted URLs.
INDIEWEB_WEBMENTION_STATUS_PUBLIC = True

# CONTENT SECURITY POLICY
# ------------------------------------------------------------------------------
# A first, measured policy: browsers report violations to /csp-report/
# (python_podcast.core.csp) and block nothing. Tighten it from the logged
# reports before switching any directive to SECURE_CSP (docs/csp.rst).
PODLOVE_CDN = "https://cdn.podlove.org"
PLAUSIBLE = "https://plausible.io"
# Media files: CloudFront (AWS_S3_CUSTOM_DOMAIN) for images and audio, and the
# bucket host of MEDIA_URL.
CSP_MEDIA_SOURCES = [f"https://{AWS_S3_CUSTOM_DOMAIN}", f"https://{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com"]
SECURE_CSP_REPORT_ONLY = {
    "default-src": [CSP.SELF],
    # Theme and player bundles (Vite manifests) are served from /static/.
    # The only inline scripts are the color modes of the themes, allowed by their hashes.
    "script-src": [
        CSP.SELF,
        COLOR_MODE_SCRIPT_HASH,
        COLOR_SCHEME_SCRIPT_HASH,
        VUE_COLOR_SCHEME_SCRIPT_HASH,
        PLAUSIBLE,
        PODLOVE_CDN,
    ],
    # The themes load their deferred stylesheets with onload="this.media='all'";
    # allow exactly that handler.
    "script-src-attr": [CSP.UNSAFE_HASHES, "'sha256-MhtPZXr7+LpJUY5qtMutB+qWfQtMaPccfe7QXtCcEYc='"],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE, PODLOVE_CDN],
    "img-src": [CSP.SELF, "data:", "https:"],
    "media-src": [CSP.SELF, *CSP_MEDIA_SOURCES],
    "font-src": [CSP.SELF, "data:", PODLOVE_CDN],
    "connect-src": [CSP.SELF, PLAUSIBLE, PODLOVE_CDN, *CSP_MEDIA_SOURCES],
    "frame-src": [CSP.SELF, PODLOVE_CDN],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    # The Wagtail page preview frames the site from its own origin.
    "frame-ancestors": [CSP.SELF],
    "form-action": [CSP.SELF],
    "report-uri": ["/csp-report/"],
}
# Per gunicorn worker; see python_podcast/core/csp.py.
CSP_REPORT_LOG_LIMIT_PER_MINUTE = env.int("CSP_REPORT_LOG_LIMIT_PER_MINUTE", default=30)

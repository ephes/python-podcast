"""
Storage aliases of the site settings.

The S3 backend lives outside the settings package. Django imports a backend by
its dotted path on first use, and a path inside ``config.settings.local`` used
to execute the development settings in the running site, which switched the
shared template options to debug. The production check therefore runs in a
fresh interpreter, because the pytest process has already imported settings
modules and would hide that import order.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings

from python_podcast.core.storage import CustomS3Boto3Storage

REPO_ROOT = Path(__file__).resolve().parents[1]

S3_BACKEND = "python_podcast.core.storage.CustomS3Boto3Storage"
S3_ALIASES = ("default", "production", "cast_public_transcripts")

DUMMY_PRODUCTION_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.production",
    "DJANGO_READ_DOT_ENV_FILE": "False",
    "DJANGO_SECRET_KEY": "test-only",
    "DATABASE_URL": "postgres:///unused",
    "DJANGO_AWS_ACCESS_KEY_ID": "test-only",
    "DJANGO_AWS_SECRET_ACCESS_KEY": "test-only",
    "DJANGO_AWS_STORAGE_BUCKET_NAME": "synthetic-bucket",
    "CLOUDFRONT_DOMAIN": "cdn.example.invalid",
    "MAILGUN_API_KEY": "test-only",
    "MAILGUN_DOMAIN": "mg.example.invalid",
    "SENTRY_DSN": "",
    "DJANGO_ADMIN_URL": "admin/",
}

# Runs with config.settings.production in a new interpreter. Python-level
# sockets are blocked so that resolving the backends cannot reach S3, and the
# database wrapper must still be unconnected at the end.
PROBE = """
import json
import socket
import sys


def _no_network(*args, **kwargs):
    raise RuntimeError("network access during storage resolution")


socket.socket.connect = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network

import django
from django.conf import settings

debug_before = settings.TEMPLATES[0]["OPTIONS"]["debug"]
django.setup()

from django.core.files.storage import storages
from django.db import connections
from django.template import engines

aliases = {}
for alias in ("default", "production", "cast_public_transcripts"):
    storage = storages[alias]
    cls = type(storage)
    aliases[alias] = {
        "backend": settings.STORAGES[alias]["BACKEND"],
        "class": f"{cls.__module__}.{cls.__qualname__}",
        "file_overwrite": storage.file_overwrite,
        "default_acl": storage.default_acl,
        "bucket_name": storage.bucket_name,
        "custom_domain": storage.custom_domain,
        "querystring_auth": storage.querystring_auth,
        "object_parameters": storage.object_parameters,
        "region_name": storage.region_name,
    }

print(json.dumps({
    "debug_before": debug_before,
    "debug_after": settings.TEMPLATES[0]["OPTIONS"]["debug"],
    "engine_debug": engines["django"].engine.debug,
    "settings_debug": settings.DEBUG,
    "local_settings_imported": "config.settings.local" in sys.modules,
    "database_connected": connections["default"].connection is not None,
    "aliases": aliases,
}))
"""


def resolve_production_storages(tmp_path):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_s3_backend_lives_outside_the_settings_package():
    assert CustomS3Boto3Storage.__module__ == "python_podcast.core.storage"
    assert CustomS3Boto3Storage.file_overwrite is False
    assert CustomS3Boto3Storage.default_acl == "public-read"
    assert settings.STORAGES["cast_public_transcripts"]["BACKEND"] == S3_BACKEND
    assert "cast_private_media" not in settings.STORAGES


def test_production_storages_resolve_without_development_settings(tmp_path):
    probe = resolve_production_storages(tmp_path)

    assert probe["settings_debug"] is False
    assert probe["debug_before"] is False
    assert probe["debug_after"] is False
    assert probe["engine_debug"] is False
    assert probe["local_settings_imported"] is False
    assert probe["database_connected"] is False

    expected = {
        "backend": S3_BACKEND,
        "class": S3_BACKEND,
        "file_overwrite": False,
        "default_acl": "public-read",
        "bucket_name": "synthetic-bucket",
        "custom_domain": "cdn.example.invalid",
        "querystring_auth": False,
        "object_parameters": {
            "CacheControl": "max-age=604800, s-maxage=604800, must-revalidate",
        },
        "region_name": "eu-central-1",
    }
    assert probe["aliases"] == {alias: expected for alias in S3_ALIASES}


def test_known_speaker_sidecars_use_private_filesystem_storage():
    assert settings.STORAGES["cast_voice_references"]["BACKEND"] == "django.core.files.storage.FileSystemStorage"
    assert str(settings.STORAGES["cast_voice_references"]["OPTIONS"]["location"]).endswith(
        "private_media/cast_voice_references"
    )

"""
Cache aliases of ``config.settings.production``.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

DUMMY_PRODUCTION_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.production",
    "DJANGO_READ_DOT_ENV_FILE": "False",
    "DJANGO_SECRET_KEY": "test-only",
    "DATABASE_URL": "postgres:///unused",
    "DJANGO_AWS_ACCESS_KEY_ID": "test-only",
    "DJANGO_AWS_SECRET_ACCESS_KEY": "test-only",
    "DJANGO_AWS_STORAGE_BUCKET_NAME": "test-only",
    "CLOUDFRONT_DOMAIN": "cdn.example.invalid",
    "MAILGUN_API_KEY": "test-only",
    "MAILGUN_DOMAIN": "mg.example.invalid",
    "SENTRY_DSN": "",
    "DJANGO_ADMIN_URL": "admin/",
}

# Writes one entry through each alias, as Wagtail picks its rendition cache,
# so the test sees where the entries land and not only the settings dict.
PROBE = """
import json
from types import SimpleNamespace
import django
from django.conf import settings
from django.core.cache import caches

django.setup()
from wagtail.images.models import Rendition
from cast.media_ingest import MediaUploadInProgress, upload_lock

user = SimpleNamespace(pk=42)
try:
    with upload_lock(user):
        try:
            with upload_lock(user):
                raise AssertionError("parallel media upload admitted")
        except MediaUploadInProgress:
            pass
        raise ConnectionAbortedError
except ConnectionAbortedError:
    pass
with upload_lock(user):
    pass


caches["default"].set("probe-default", 1)
Rendition.cache_backend.set("probe-rendition", 1)
print(json.dumps({
    "caches": settings.CACHES,
    "upload_locks": settings.CAST_MEDIA_UPLOAD_LOCK_DIR,
    "rendition_backend_is_renditions": Rendition.cache_backend is caches["renditions"],
}))
"""


def load_production_caches(cache_location):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(cache_location)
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


def test_production_caches_are_sized_and_keep_renditions_apart(tmp_path):
    cache_location = tmp_path / "cache"
    probe = load_production_caches(cache_location)
    caches = probe["caches"]

    # Django's default of 300 entries culled live rate-limit counters.
    for alias in ("default", "renditions"):
        assert caches[alias]["BACKEND"] == "django.core.cache.backends.filebased.FileBasedCache"
        assert caches[alias]["OPTIONS"]["MAX_ENTRIES"] >= 10000
        assert caches[alias]["TIMEOUT"] == 600
    assert caches["default"]["LOCATION"] == str(cache_location)
    assert caches["renditions"]["LOCATION"] == str(cache_location / "renditions")

    assert probe["upload_locks"] == str(cache_location / "upload-locks")
    assert probe["rendition_backend_is_renditions"] is True
    assert len(list(cache_location.glob("*.djcache"))) == 1
    assert len(list((cache_location / "renditions").glob("*.djcache"))) == 1

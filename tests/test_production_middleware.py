"""
Middleware order of ``config.settings.production`` and the headers of static
files served by WhiteNoise.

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
    "DJANGO_ALLOWED_HOSTS": "testserver",
}

# WhiteNoise indexes STATIC_ROOT when the middleware chain is built, so the
# probe points it at a temporary directory with one file before the first
# request.
PROBE = """
import json
import sys
from pathlib import Path

import django
from django.conf import settings
from django.test import Client

django.setup()
static_root = Path(sys.argv[1])
(static_root / "probe.css").write_text("body {}")
settings.STATIC_ROOT = str(static_root)

client = Client()
static = client.get("/static/probe.css", secure=True)
insecure = client.get("/static/probe.css")
print(json.dumps({
    "middleware": settings.MIDDLEWARE,
    "static_status": static.status_code,
    "static_headers": dict(static.headers),
    "insecure_status": insecure.status_code,
    "insecure_location": insecure.headers.get("Location"),
}))
"""

WHITENOISE = "whitenoise.middleware.WhiteNoiseMiddleware"
SECURITY = "django.middleware.security.SecurityMiddleware"
CSP = "django.middleware.csp.ContentSecurityPolicyMiddleware"


def load_production_probe(tmp_path):
    static_root = tmp_path / "static"
    static_root.mkdir()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path / "cache")
    result = subprocess.run(
        [sys.executable, "-c", PROBE, str(static_root)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_whitenoise_is_listed_once_directly_after_security_middleware(tmp_path):
    middleware = load_production_probe(tmp_path)["middleware"]

    assert middleware.count(WHITENOISE) == 1
    assert middleware.index(WHITENOISE) == middleware.index(SECURITY) + 1
    assert middleware.index(WHITENOISE) < middleware.index(CSP)


def test_static_files_get_security_headers_but_no_csp(tmp_path):
    probe = load_production_probe(tmp_path)
    headers = {name.lower(): value for name, value in probe["static_headers"].items()}

    assert probe["static_status"] == 200
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["cross-origin-opener-policy"] == "same-origin"
    assert "content-security-policy-report-only" not in headers
    assert "content-security-policy" not in headers


def test_static_files_over_http_are_redirected_to_https(tmp_path):
    probe = load_production_probe(tmp_path)

    assert probe["insecure_status"] == 301
    assert probe["insecure_location"] == "https://testserver/static/probe.css"

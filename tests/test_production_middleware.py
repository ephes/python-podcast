"""
Middleware order of ``config.settings.production``, the headers of static
files served by WhiteNoise and how long browsers keep them.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from django.contrib.staticfiles import finders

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
cached_names = json.loads(sys.argv[2])
for name in ["probe.css", *cached_names]:
    (static_root / name).parent.mkdir(parents=True, exist_ok=True)
    (static_root / name).write_text("body {}")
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
    "cache_control": {
        name: client.get(f"/static/{name}", secure=True).headers["Cache-Control"] for name in cached_names
    },
    "vite_prefixes": [app["static_url_prefix"] for app in settings.DJANGO_VITE.values()],
}))
"""

WHITENOISE = "whitenoise.middleware.WhiteNoiseMiddleware"
SECURITY = "django.middleware.security.SecurityMiddleware"
CSP = "django.middleware.csp.ContentSecurityPolicyMiddleware"


def load_production_probe(tmp_path, cached_names=()):
    static_root = tmp_path / "static"
    static_root.mkdir()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path / "cache")
    result = subprocess.run(
        [sys.executable, "-c", PROBE, str(static_root), json.dumps(list(cached_names))],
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


def vite_directories():
    """The manifests of the installed themes and the player, by static directory."""
    names = ("cast_vue/", "cast_react/", "cast_svelte/", "cast_bootstrap5/vite/", "cast/vite/")
    return {name: Path(finders.find(f"{name}manifest.json")) for name in names}


def files_named_by_vite(manifest):
    chunks = json.loads(manifest.read_text()).values()
    return {name for chunk in chunks for name in (chunk["file"], *chunk.get("css", ()), *chunk.get("assets", ()))}


def test_browsers_keep_exactly_the_files_with_a_checksum_in_their_name(tmp_path):
    forever = {
        "css/project.0123456789ab.css",
        "cast_vue/main-B-vf2pZp.0123456789ab.css",
        "cast_webcomponents/fonts/label.0123456789ab.woff2",
    }
    briefly = {
        "css/project.css",
        "css/persistent-player.min.css",
        "js/some-renderer.js",  # eight letters after the hyphen, but not from Vite
        "cast_webcomponents/theme.js",
    }
    directories = vite_directories()
    for directory, manifest in directories.items():
        built = files_named_by_vite(manifest)
        assert built, directory
        for path in manifest.parent.iterdir():
            (forever if path.name in built else briefly).add(f"{directory}{path.name}")

    probe = load_production_probe(tmp_path, sorted(forever | briefly))

    assert set(probe["vite_prefixes"]) == set(directories)
    kept = {name for name, value in probe["cache_control"].items() if value == "max-age=315360000, public, immutable"}
    assert kept == forever
    assert {probe["cache_control"][name] for name in briefly} == {"max-age=60, public"}

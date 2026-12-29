"""Content-Security-Policy-Report-Only and its report endpoint (PP-6, docs/csp.rst).

The endpoint tests follow the homepage project, which the endpoint is adapted from.
"""

import base64
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from django.core.cache import cache
from django.urls import reverse

from tests.test_production_hsts import DUMMY_PRODUCTION_ENV, REPO_ROOT

TEMPLATES = Path(__file__).resolve().parents[1] / "python_podcast" / "templates"


def policy_directives(header):
    return dict(part.strip().split(" ", 1) for part in header.split(";") if part.strip())


def blocked_inline_scripts(response):
    """Inline scripts of the page that its own report-only policy would report."""
    allowed = policy_directives(response.headers["Content-Security-Policy-Report-Only"])["script-src"].split()
    blocked = []
    for script in BeautifulSoup(response.content, "html.parser").find_all("script", src=False):
        digest = base64.b64encode(hashlib.sha256(script.string.encode()).digest()).decode()
        if (
            script.get("type") not in {"application/json", "application/ld+json"}
            and f"'sha256-{digest}'" not in allowed
        ):
            blocked.append(script.string)
    return blocked


@pytest.fixture
def show(db, settings, monkeypatch):
    from cast.models import Podcast
    from django_vite.core.asset_loader import DjangoViteAssetLoader
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale, Page, Site

    from python_podcast.users.tests.factories import UserFactory

    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)
    return root.add_child(instance=Podcast(title="Show", slug="show", owner=UserFactory()))


@pytest.mark.parametrize("theme", ["bootstrap5", "pp"])
def test_html_responses_carry_the_report_only_policy(client, show, theme):
    show.template_base_dir = theme
    show.save()

    response = client.get("/show/")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers
    directives = policy_directives(response.headers["Content-Security-Policy-Report-Only"])
    assert directives["default-src"] == "'self'"
    assert directives["object-src"] == "'none'"
    assert directives["frame-ancestors"] == "'self'"
    assert directives["base-uri"] == "'self'"
    assert directives["form-action"] == "'self'"
    assert directives["report-uri"] == reverse("csp_report")


@pytest.mark.parametrize("theme", ["bootstrap5", "pp"])
@pytest.mark.parametrize("player", ["podlove", "custom"])
def test_public_pages_have_no_inline_script_the_policy_reports(client, show, settings, theme, player):
    from datetime import timedelta

    from cast.models import Audio, Episode
    from wagtail.models import Collection

    settings.CAST_AUDIO_PLAYER = player
    settings.PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = player == "custom"  # as in production
    show.template_base_dir = theme
    show.save()
    collection = Collection.get_first_root_node() or Collection.add_root(name="Root")
    audio = Audio(
        user=show.owner,
        collection=collection,
        title="Audio",
        mp3="cast_audio/folge.mp3",
        duration=timedelta(seconds=60),
    )
    audio.save(duration=False, cache_file_sizes=False)
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=show.owner, podcast_audio=audio))

    for path in (
        "/show/",
        "/show/?search=Folge",
        "/show/folge/",
        "/show/feed/",
        "/about/",
        "/impressum/",
        "/missing/",
    ):
        response = client.get(path)
        assert response.status_code == (404 if path == "/missing/" else 200), path
        assert blocked_inline_scripts(response) == [], path
        if player == "custom" and path == "/show/folge/":
            assert b"persistent-player.min.js" in response.content, path


def test_subscribe_button_gets_its_data_as_json(client, show, settings):
    from datetime import timedelta

    from cast.models import Audio, Episode
    from wagtail.models import Collection

    # The page names only feeds that list an episode.
    collection = Collection.get_first_root_node() or Collection.add_root(name="Root")
    audio = Audio(user=show.owner, collection=collection, title="Audio", duration=timedelta(seconds=60))
    audio.mp3.name = "cast_audio/folge.mp3"
    audio.m4a.name = "cast_audio/folge.m4a"
    audio.save(duration=False, cache_file_sizes=False)
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=show.owner, podcast_audio=audio))
    settings.CAST_FOLLOW_LINKS = {"apple_podcasts": "https://podcasts.example/show"}
    show.title = 'Show </script> "eins"'
    show.template_base_dir = "bootstrap5"
    show.description = "<p>Über Python</p>"
    show.save()

    page = BeautifulSoup(client.get("/show/feed/").content, "html.parser")
    data = json.loads(page.find(id="podlove-subscribe-data").string)

    assert data["title"] == 'Show </script> "eins"'
    assert data["description"] == "Über Python"
    assert {feed["format"] for feed in data["feeds"]} == {"mp3", "aac"}
    assert data["feeds"][0]["url"].startswith("http://testserver/show/feed/podcast/")
    assert data["feeds"][0]["directory-url-itunes"] == "https://podcasts.example/show"
    scripts = [script["src"] for script in page.find_all("script", src=re.compile("subscribe"))]
    assert [src.rsplit("/", 1)[-1] for src in scripts] == ["podlove-subscribe.js", "app.js"]


def test_the_allowed_inline_handler_hash_matches_the_theme_templates(settings):
    handlers = {
        match
        for template in TEMPLATES.glob("cast/*/base.html")
        for match in re.findall(r'\son[a-z]+="([^"]*)"', template.read_text())
    }
    assert handlers == {"this.media='all'"}
    digest = base64.b64encode(hashlib.sha256(b"this.media='all'").digest()).decode()
    assert settings.SECURE_CSP_REPORT_ONLY["script-src-attr"] == ["'unsafe-hashes'", f"'sha256-{digest}'"]


class _CspLog:
    def __init__(self, caplog):
        self._caplog = caplog

    @property
    def records(self):
        return [record for record in self._caplog.records if record.name == "python_podcast.csp"]


@pytest.fixture()
def csp_log(db, caplog):
    from python_podcast.core import csp

    cache.clear()
    csp._budget.reset()
    caplog.set_level(logging.WARNING, logger="python_podcast.csp")
    return _CspLog(caplog)


def _report(client, payload, content_type="application/csp-report"):
    return client.post(reverse("csp_report"), data=json.dumps(payload), content_type=content_type, secure=True)


def test_csp_report_is_logged_without_queries(client, csp_log):
    payload = {
        "csp-report": {
            "document-uri": "https://testserver/newsletter/confirm/SECRET-CODE/?state=x",
            "violated-directive": "script-src-elem",
            "effective-directive": "script-src-elem",
            "blocked-uri": "https://evil.example/x.js?token=SECRET-TOKEN",
            "source-file": "https://testserver/static/app.js?v=SECRET-V",
            "line-number": 12,
        }
    }
    assert _report(client, payload).status_code == 204
    (record,) = csp_log.records
    message = record.getMessage()
    assert "script-src-elem" in message
    assert "https://evil.example" in message
    assert "document=testserver/newsletter/ " in message
    assert "source=testserver/static/:12" in message
    assert "SECRET" not in message


def test_reporting_api_format_is_accepted(client, csp_log):
    payload = [
        {
            "type": "csp-violation",
            "url": "https://testserver/show/?q=SECRET",
            "body": {
                "documentURL": "https://testserver/show/?q=SECRET",
                "effectiveDirective": "img-src",
                "blockedURL": "data",
            },
        },
        {"type": "deprecation", "body": {}},
    ]
    assert _report(client, payload, "application/reports+json").status_code == 204
    (record,) = csp_log.records
    assert "img-src" in record.getMessage()
    assert "document=testserver/show/ " in record.getMessage()
    assert "SECRET" not in record.getMessage()


@pytest.mark.parametrize(
    ("media_type", "legacy_shape", "status"),
    [
        ("application/csp-report; charset=UTF-8", True, 204),
        ("application/reports+json; charset=UTF-8", False, 204),
        ("application/csp-report", False, 400),
        ("application/reports+json", True, 400),
        ("application/json", True, 415),
    ],
)
def test_csp_report_shape_matches_media_type(client, csp_log, media_type, legacy_shape, status):
    payload = (
        {"csp-report": {"effective-directive": "script-src"}}
        if legacy_shape
        else [{"type": "csp-violation", "body": {"effectiveDirective": "script-src"}}]
    )
    assert _report(client, payload, media_type).status_code == status
    assert len(csp_log.records) == (1 if status == 204 else 0)


def test_empty_reporting_api_batch_is_accepted(client, csp_log):
    assert _report(client, [], "application/reports+json").status_code == 204
    assert csp_log.records == []


def test_reporting_api_stops_reading_after_five_supported_reports(client, csp_log, monkeypatch):
    from python_podcast.core import csp

    class CountingBatch(list):
        reads = 0

        def __iter__(self):
            for item in super().__iter__():
                self.reads += 1
                yield item

    def violation(line):
        return {"type": "csp-violation", "body": {"lineNumber": line}}

    batch = CountingBatch(
        [
            None,
            violation(1),
            {"type": "deprecation", "body": {}},
            violation(2),
            {"type": "csp-violation", "body": []},
            violation(3),
            violation(4),
            violation(5),
            violation(6),
        ]
    )
    monkeypatch.setattr(csp, "json", SimpleNamespace(loads=lambda body: batch))

    assert _report(client, [], "application/reports+json").status_code == 204
    assert [record.getMessage().rsplit(":", 1)[1] for record in csp_log.records] == ["1", "2", "3", "4", "5"]
    assert batch.reads == 8


@pytest.mark.parametrize("reporting_api", [False, True], ids=["legacy", "reporting-api"])
def test_csp_reports_omit_opaque_document_and_external_source_paths(client, csp_log, reporting_api):
    document = "https://testserver/opaque-document-id/private"
    source = "https://assets.example.test/static/opaque-source-id/app.js"
    if reporting_api:
        payload = [{"type": "csp-violation", "body": {"documentURL": document, "sourceFile": source}}]
        response = _report(client, payload, "application/reports+json")
    else:
        response = _report(client, {"csp-report": {"document-uri": document, "source-file": source}})

    assert response.status_code == 204
    (record,) = csp_log.records
    assert "document=https://testserver source=https://assets.example.test:-" in record.getMessage()
    assert "opaque-" not in record.getMessage()


@pytest.mark.parametrize("value", ["inline", "eval", "data", "", "wasm-eval"])
def test_keyword_blocked_uris_are_kept(client, csp_log, value):
    payload = {
        "csp-report": {
            "document-uri": "https://python-podcast.de/",
            "effective-directive": "script-src",
            "blocked-uri": value,
        }
    }
    assert _report(client, payload).status_code == 204
    (record,) = csp_log.records
    assert f"directive=script-src blocked={value or '-'} " in record.getMessage()


def test_csp_report_reduces_known_non_http_urls_to_their_scheme(client, csp_log):
    payload = {"csp-report": {"blocked-uri": "blob:https://example.test/private-value"}}
    assert _report(client, payload).status_code == 204
    (record,) = csp_log.records
    assert "blocked=blob " in record.getMessage()
    assert "private-value" not in record.getMessage()


@pytest.mark.parametrize("blocked", ["synthetic-label", "synthetic-label:opaque"])
def test_csp_report_logs_only_known_labels(client, csp_log, blocked):
    payload = {
        "csp-report": {
            "effective-directive": "synthetic-directive",
            "blocked-uri": blocked,
            "document-uri": "synthetic-document",
            "source-file": "synthetic-source:opaque",
        }
    }
    assert _report(client, payload).status_code == 204
    (record,) = csp_log.records
    message = record.getMessage()
    assert "directive=other blocked=other document=other source=other:-" in message
    assert "synthetic-" not in message


def test_csp_report_endpoint_rejects_other_methods(client, csp_log):
    assert client.get(reverse("csp_report")).status_code == 405
    assert csp_log.records == []


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'"x"', b"{" * 5000], ids=["text", "list", "string", "deep"])
def test_invalid_reports_are_rejected(client, csp_log, body):
    response = client.post(reverse("csp_report"), data=body, content_type="application/csp-report")
    assert response.status_code == 400
    assert csp_log.records == []


def test_oversized_reports_are_refused_without_logging(client, csp_log):
    body = json.dumps({"csp-report": {"document-uri": "https://python-podcast.de/", "x": "a" * 20_000}})
    response = client.post(reverse("csp_report"), data=body, content_type="application/csp-report")
    assert response.status_code == 413
    assert csp_log.records == []


def test_report_logging_is_rate_limited(client, csp_log, settings, monkeypatch):
    from python_podcast.core import csp

    monkeypatch.setattr(csp.time, "monotonic", lambda: 120.0)  # one minute throughout
    settings.CSP_REPORT_LOG_LIMIT_PER_MINUTE = 3
    payload = {"csp-report": {"document-uri": "https://python-podcast.de/", "effective-directive": "img-src"}}
    for _ in range(10):
        assert _report(client, payload).status_code == 204
    messages = [record.getMessage() for record in csp_log.records]
    assert len([m for m in messages if m.startswith("CSP report-only violation")]) == 3
    assert len([m for m in messages if "suppressed" in m]) == 1


def test_report_fields_are_truncated(client, csp_log):
    payload = {
        "csp-report": {
            "document-uri": "https://python-podcast.de/" + "p" * 2000,
            "effective-directive": "d" * 500,
            "blocked-uri": "https://" + "h" * 300 + ".example/",
        }
    }
    assert _report(client, payload).status_code == 204
    assert len(csp_log.records[0].getMessage()) < 900


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ("https://testserver/accounts/confirm-email/SECRET-CONFIRMATION-KEY/", "testserver/accounts/"),
        ("https://testserver/accounts/password/reset/key/SECRET-uid-SECRET-key/", "testserver/accounts/"),
        ("https://testserver/accounts%2Fconfirm-email%2FSECRET-KEY/", "https://testserver"),
        ("https://testserver/SECRET-FIRST/", "https://testserver"),
        ("https://testserver/static/js/app.js", "testserver/static/"),
        ("https://cdn.example/static/SECRET-TOKEN/lib.js", "https://cdn.example"),
        ("https://testserver/static/../accounts/SECRET/", "testserver/static/"),
        ("https://testserver/static/%2e%2e/SECRET", "testserver/static/"),
        ("https://foreign.example/private/SECRET-PATH/", "https://foreign.example"),
        ("https://user:SECRET-PW@testserver/show/", "testserver/show/"),
        ("http://[::1]:8000/show/a-post/", "http://[::1]:8000"),
        ("http://testserver/show/a-post/", "http://testserver"),
        ("https://testserver:444/show/a-post/", "https://testserver:444"),
        ("https://testserver:443/show/a-post/", "testserver:443/show/"),
        ("https://testserver/", "https://testserver"),
        ("https://testserver:99999/", "invalid"),
    ],
)
def test_locations_keep_only_known_same_origin_prefixes(client, csp_log, document, expected):
    payload = {"csp-report": {"document-uri": document, "effective-directive": "script-src"}}
    assert _report(client, payload).status_code == 204
    message = csp_log.records[0].getMessage()
    assert f"document={expected} " in message
    assert "SECRET" not in message


def test_concurrent_admissions_respect_the_budget(settings, monkeypatch):
    import threading

    from python_podcast.core import csp

    monkeypatch.setattr(csp.time, "monotonic", lambda: 120.0)  # one minute throughout
    settings.CSP_REPORT_LOG_LIMIT_PER_MINUTE = 5
    csp._budget.reset()
    results = []
    lock = threading.Lock()

    def worker():
        for _ in range(50):
            outcome = csp._budget.admit()
            with lock:
                results.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert sum(1 for log_it, _ in results if log_it) == 5
    assert sum(1 for _, notice in results if notice) == 1


def test_reports_never_write_the_cache(client, csp_log, monkeypatch):
    writes = []
    for name in ("set", "add", "incr", "set_many"):
        monkeypatch.setattr(cache, name, lambda *args, _name=name, **kwargs: writes.append(_name))
    payload = {"csp-report": {"document-uri": "https://testserver/", "effective-directive": "img-src"}}
    for _ in range(5):
        assert _report(client, payload).status_code == 204
    assert writes == []


def test_budget_rollover_is_monotonic(settings, monkeypatch):
    from python_podcast.core import csp

    settings.CSP_REPORT_LOG_LIMIT_PER_MINUTE = 1
    budget = csp._MinuteBudget()
    now = {"t": 120.0}
    monkeypatch.setattr(csp.time, "monotonic", lambda: now["t"])
    assert budget.admit() == (True, False)
    assert budget.admit() == (False, True)
    now["t"] = 180.0  # next minute
    assert budget.admit() == (True, False)
    assert budget.admit() == (False, True)
    now["t"] = 179.0  # a late reader of the previous minute must not reopen it
    assert budget.admit() == (False, False)
    now["t"] = 180.5
    assert budget.admit() == (False, False)


PRODUCTION_PROBE = """
import json
import django
django.setup()
from django.conf import settings
print(json.dumps({
    "csp_middleware": "django.middleware.csp.ContentSecurityPolicyMiddleware" in settings.MIDDLEWARE,
    "enforced": settings.SECURE_CSP,
    "media_src": [str(v) for v in settings.SECURE_CSP_REPORT_ONLY["media-src"]],
    "report_uri": settings.SECURE_CSP_REPORT_ONLY["report-uri"],
}))
"""


def test_production_settings_report_and_do_not_enforce(tmp_path):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", PRODUCTION_PROBE],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    values = json.loads(result.stdout.strip().splitlines()[-1])
    assert values == {
        "csp_middleware": True,
        "enforced": {},
        "media_src": ["'self'", "https://cdn.example.invalid", "https://test-only.s3.amazonaws.com"],
        "report_uri": ["/csp-report/"],
    }


def test_report_endpoint_needs_no_csrf_token():
    from python_podcast.core import csp

    assert csp.csp_report.csrf_exempt

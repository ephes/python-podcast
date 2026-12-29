"""
The cache of pages for guests in ``config.settings.production`` (docs/guest_pages.rst).

The settings need deploy-only environment variables, so they are loaded in a
subprocess, as in ``test_production_middleware``.
"""

import json
import os
import subprocess
import sys

import pytest

from tests.test_production_middleware import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = """
import json
import django
from django.conf import settings

django.setup()
from django.contrib.auth.models import AnonymousUser, User
from django.middleware.csrf import CsrfViewMiddleware
from django.test import RequestFactory
from django.utils.module_loading import import_string
from guestcache.apps import check_settings
from guestcache.conf import Names, config

layers = map(import_string, settings.MIDDLEWARE)
[csrf] = [layer for layer in layers if isinstance(layer, type) and issubclass(layer, CsrfViewMiddleware)]
csrf._reject = lambda self, request, reason: "refused"  # The page about it would need a database.


# A form without a token, as pages from the cache contain it.
def send_form(user, **headers):
    request = RequestFactory(enforce_csrf_checks=True).post("/select-theme/", secure=True, headers=headers)
    request.user = user
    return csrf(lambda request: None).process_view(request, lambda request: None, (), {}) or "accepted"


here = {"origin": "https://testserver", "sec-fetch-site": "same-origin"}

print(json.dumps({
    "forms": {
        "guest": send_form(AnonymousUser(), **here),
        "guest from another site": send_form(
            AnonymousUser(), **{"origin": "https://foreign.example", "sec-fetch-site": "cross-site"}
        ),
        "guest of a silent browser": send_form(AnonymousUser(), referer="https://testserver/"),
        "logged in": send_form(User(username="editor"), **here),
    },
    "apps": settings.INSTALLED_APPS,
    "middleware": settings.MIDDLEWARE,
    "processors": settings.TEMPLATES[0]["OPTIONS"]["context_processors"],
    "problems": [str(problem) for problem in check_settings(None)],
    "feeds": settings.CACHES[settings.CACHE_MIDDLEWARE_ALIAS]["BACKEND"],
    "comments_timeout": getattr(settings, "COMMENTS_TIMEOUT", 7200),
    "ttl": config()["TTL"],
    "views": sorted(config()["VIEWS"]),
    "player_passes": "HTTP_X_CAST_ENHANCED_NAV" not in Names(config()["IGNORED_HEADERS"]),
}))
"""


def load(tmp_path, **switch):
    env = {name: os.environ.get(name, "") for name in ("PATH", "HOME")}
    env |= DUMMY_PRODUCTION_ENV | {"DJANGO_CACHE_LOCATION": str(tmp_path)} | switch
    result = subprocess.run(
        [sys.executable, "-c", PROBE], cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_cache_for_guests_is_complete(tmp_path):
    found = load(tmp_path)
    middleware = found["middleware"]
    here = middleware.index("guestcache.middleware.GuestCache")

    assert found["problems"] == []
    # The persistent player loads pages with a header of its own; they are the same as without it.
    assert not found["player_passes"]
    # Static files and the redirect to https come before it, everything that looks at the visitor after it.
    assert middleware.index("whitenoise.middleware.WhiteNoiseMiddleware") < here
    assert here < middleware.index("django.middleware.csp.ContentSecurityPolicyMiddleware")
    assert here < middleware.index("django.contrib.sessions.middleware.SessionMiddleware")
    assert "guestcache.csrf.GuestCsrf" in middleware
    assert "django.middleware.csrf.CsrfViewMiddleware" not in middleware
    # django-cast's own feed cache would hand on outdated feeds.
    assert found["feeds"].endswith(".DummyCache")


def test_switch_brings_back_the_site_without_the_cache(tmp_path):
    found = load(tmp_path, DJANGO_GUESTCACHE="False")

    assert "guestcache" not in found["apps"]
    assert "guestcache.middleware.GuestCache" not in found["middleware"]
    assert found["feeds"].endswith(".FileBasedCache")


@pytest.mark.parametrize("switch", ["True", "False"])
def test_pages_from_the_cache_can_send_their_forms_before_and_after_the_switch(tmp_path, switch):
    """A visitor may have opened the page, which has no token, before the cache was switched off."""
    found = load(tmp_path, DJANGO_GUESTCACHE=switch)

    assert found["forms"] == {
        "guest": "accepted",
        "guest from another site": "refused",
        "guest of a silent browser": "refused",
        "logged in": "refused",
    }
    # A comment form has to outlive its page in the cache by far.
    assert found["comments_timeout"] >= found["ttl"] + 12 * 60 * 60


@pytest.mark.parametrize("view", ["about", "dsgvo", "impressum"])
def test_listed_views_exist(tmp_path, view):
    from django.urls import reverse

    assert view in load(tmp_path)["views"]
    assert reverse(view)

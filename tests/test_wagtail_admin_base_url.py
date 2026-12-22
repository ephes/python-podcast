"""Wagtail puts ``WAGTAILADMIN_BASE_URL`` in front of the links in its emails.

The production and staging settings need deploy-only environment variables, so
they are loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.urls import reverse
from test_production_hsts import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = """
import json
import django
from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse

django.setup()
from django.contrib.auth import get_user_model

print(json.dumps({
    "base_url": settings.WAGTAILADMIN_BASE_URL,
    "account_path": reverse("wagtailadmin_account"),
    "email": render_to_string("wagtailadmin/notifications/base.txt", {"user": get_user_model()()}),
}))
"""


@pytest.mark.parametrize(
    "module, site",
    [
        ("production", "https://python-podcast.de"),
        ("staging", "https://python-podcast.staging.django-cast.com"),
    ],
)
def test_deployed_notification_emails_link_to_their_own_site(tmp_path, module, site):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_SETTINGS_MODULE"] = f"config.settings.{module}"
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
    loaded = json.loads(result.stdout.strip().splitlines()[-1])

    assert loaded["base_url"] == site
    assert loaded["account_path"] == "/cms/account/"
    assert f"{site}/cms/account/#tab-notifications" in loaded["email"]


def test_admin_stays_below_the_cms_path():
    assert reverse("wagtailadmin_home") == "/cms/"
    assert reverse("wagtailadmin_login") == "/cms/login/"
    email = render_to_string("wagtailadmin/notifications/base.txt", {"user": get_user_model()()})
    assert f"{settings.WAGTAILADMIN_BASE_URL}/cms/account/#tab-notifications" in email
    assert settings.WAGTAILADMIN_BASE_URL.startswith("http")

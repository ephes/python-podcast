"""
The conversion service for images and videos is on only with an address and a key.

The settings of production and staging need deploy-only environment variables, so they are
loaded in a subprocess with dummy values. The deploy always writes both variables and leaves them empty
as long as a site does not use the service.
"""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings
from test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = """
import json
import django

django.setup()

from cast import appsettings
from cast.checks import check_conversion, check_rendition_task_backend
from cast.mediahelm import is_configured

print(json.dumps({
    "base": appsettings.CAST_MEDIAHELM_API_BASE,
    "key": appsettings.CAST_MEDIAHELM_API_KEY,
    "configured": is_configured(),
    "problems": [message.id for message in check_conversion() + check_rendition_task_backend()],
}))
"""

BASE = "https://convert.example.invalid"
KEY = "test-only-key"


@pytest.mark.parametrize("module", ["production", "staging"])
@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({}, {"base": "", "key": "", "configured": False, "problems": []}),
        (
            {"CAST_MEDIAHELM_API_BASE": "", "CAST_MEDIAHELM_API_KEY": ""},
            {"base": "", "key": "", "configured": False, "problems": []},
        ),
        (
            # No problem also means that the worker's queue can look after the jobs.
            {"CAST_MEDIAHELM_API_BASE": BASE, "CAST_MEDIAHELM_API_KEY": KEY},
            {"base": BASE, "key": KEY, "configured": True, "problems": []},
        ),
    ],
    ids=["unset", "empty", "set"],
)
def test_deployed_settings_read_the_conversion_service_from_the_environment(tmp_path, module, variables, expected):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env["DJANGO_SETTINGS_MODULE"] = f"config.settings.{module}"
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    env.update(variables)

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
    assert json.loads(result.stdout.strip().splitlines()[-1]) == expected


def test_tests_never_use_the_conversion_service():
    assert (settings.CAST_MEDIAHELM_API_BASE, settings.CAST_MEDIAHELM_API_KEY) == ("", "")

"""
Database options of ``config.settings.production``.

The production settings need deploy-only environment variables, so they are
loaded in a subprocess with dummy values instead of being imported here.
"""

import json
import os
import subprocess
import sys

import pytest
from django.db import connection

from tests.test_production_cache import DUMMY_PRODUCTION_ENV, REPO_ROOT

PROBE = """
import json
from django.conf import settings

default = settings.DATABASES["default"]
print(json.dumps({key: default.get(key) for key in (
    "ATOMIC_REQUESTS", "CONN_HEALTH_CHECKS", "CONN_MAX_AGE", "OPTIONS"
)}))
"""


@pytest.mark.parametrize("module", ["production", "staging"])
def test_production_prepares_statements_without_atomic_requests(tmp_path, module):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV)
    env.update(DJANGO_SETTINGS_MODULE=f"config.settings.{module}", DJANGO_CACHE_LOCATION=str(tmp_path))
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
    assert json.loads(result.stdout.strip().splitlines()[-1]) == {
        "ATOMIC_REQUESTS": False,
        "CONN_HEALTH_CHECKS": True,
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"server_side_binding": True, "prepare_threshold": 2},
    }


@pytest.mark.django_db(transaction=True)
def test_missing_page_keeps_the_prepared_statements(client):
    """With ATOMIC_REQUESTS a 404 rolls back, and psycopg then drops every prepared statement."""
    if connection.vendor != "postgresql":
        pytest.skip("only PostgreSQL has prepared statements")

    def prepared():
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_prepared_statements")
            return cursor.fetchone()[0]

    for _ in range(4):
        assert client.get("/no-such-page/").status_code == 404
    before = prepared()
    assert before > 0
    client.get("/no-such-page/")
    assert prepared() >= before

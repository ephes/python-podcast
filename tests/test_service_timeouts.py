"""A service that does not answer must not hold a request for minutes."""

import json
import os
import subprocess
import sys
from pathlib import Path

from test_transcript_storage_config import DUMMY_PRODUCTION_ENV

REPO_ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import json
import django
from django.core.files.storage import storages
from django.core.mail import get_connection

django.setup()
s3 = storages["default"].connection.meta.client.meta.config
print(json.dumps({
    "s3": [s3.connect_timeout, s3.read_timeout, s3.retries["total_max_attempts"], s3.signature_version],
    "mail": get_connection().timeout,
}))
"""


def test_production_gives_up_soon_on_s3_and_mailgun(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", PROBE],
        cwd=REPO_ROOT,
        env={**os.environ, **DUMMY_PRODUCTION_ENV, "DJANGO_CACHE_LOCATION": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1]) == {"s3": [2, 10, 2, "s3v4"], "mail": [3, 10]}

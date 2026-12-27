"""Failed requests in the log of production: status and URL pattern, no secret of a link (docs/deploy.rst, "Logging").

All keys and addresses are made up.
"""

import io
import logging
import os
import subprocess
import sys
from unittest import mock

import pytest
from django.test import Client, RequestFactory
from test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

from python_podcast.core.log_format import RequestFormatter

KEY = "made-up-key-of-a-subscriber-0123456789abcdef"
CONFIRM = f"/newsletter/confirm/{KEY}/"
CONFIRM_PATTERN = "/newsletter/confirm/<str:token>/"

# The logging configuration of production in a fresh process.
PROBE = """
import sys
import django
import sentry_sdk
from django.conf import settings
from django.core.signals import got_request_exception
from django.http import HttpResponse
from django.test import RequestFactory
from django.utils.log import log_response
from sentry_sdk.integrations.django import DjangoIntegration

django.setup()
settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
from django.core import mail

mail.outbox = []
events = []
sentry_sdk.init(
    dsn="https://key@example.invalid/1",
    integrations=[DjangoIntegration()],
    before_send=lambda event, hint: events.append(event),  # recorded, not sent
)
request = RequestFactory().get(sys.argv[1])
for status in (400, 403, 404):
    log_response("Failed: %s", request.path, response=HttpResponse(status=status), request=request)
try:
    raise ValueError("no such row")
except ValueError as error:
    got_request_exception.send(sender=None, request=request)
    log_response("Failed: %s", request.path, response=HttpResponse(status=500), request=request, exception=error)
print(len(events), "no such row" in str(events), [message.subject for message in mail.outbox])
"""


def test_production_uses_the_format(tmp_path):
    env = {name: os.environ.get(name, "") for name in ("PATH", "HOME")} | DUMMY_PRODUCTION_ENV
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", PROBE, CONFIRM],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert KEY not in result.stderr
    for level, reason in (
        ("WARNING", "Bad Request"),
        ("WARNING", "Forbidden"),
        ("WARNING", "Not Found"),
        ("ERROR", "Internal Server Error"),
    ):
        [line] = [line for line in result.stderr.splitlines() if line.endswith(f" {reason}: {CONFIRM_PATTERN}")]
        assert line.startswith(f"{level} ")
    assert "ValueError: no such row" in result.stderr
    # Sentry and the error mail work as before.
    sentry_and_mail = result.stdout.splitlines()[-1]
    assert sentry_and_mail.startswith("1 True ")
    assert "ERROR: Internal Server Error: /newsletter/confirm/[Filtered]/" in sentry_and_mail


@pytest.fixture
def log():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(RequestFormatter("%(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(handler)
    yield stream
    logging.getLogger().removeHandler(handler)


@pytest.fixture
def visitor():
    return Client(raise_request_exception=False, enforce_csrf_checks=True)


@pytest.mark.django_db
def test_invalid_newsletter_link(visitor, log):
    assert visitor.get(CONFIRM).status_code == 404
    assert log.getvalue() == f"WARNING django.request Not Found: {CONFIRM_PATTERN}\n"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path, pattern",
    [
        (f"/accounts/password/reset/key/1-{KEY}/", "/accounts/password/reset/key/(?P<uidb36>"),
        (f"/accounts/confirm-email/{KEY}/", "/accounts/confirm-email/(?P<key>"),
        (CONFIRM, CONFIRM_PATTERN),
        (f"/newsletter/confirm/{KEY}/more/", "/^((?:["),
    ],
)
def test_failed_check_of_the_form(visitor, log, path, pattern):
    # Django's own message quotes this referrer.
    referrer = f"https://other.example.invalid{path}"
    assert visitor.post(path, secure=True, headers={"referer": referrer}).status_code == 403
    assert f"WARNING django.security.csrf Forbidden: {pattern}" in log.getvalue()
    assert KEY not in log.getvalue()


@pytest.mark.django_db
def test_mistyped_link_and_unknown_host(visitor, log):
    assert visitor.get(f"/unknown.php/{KEY}").status_code == 404
    assert "WARNING django.request Not Found: (no matching URL)\n" in log.getvalue()
    assert visitor.get(CONFIRM, headers={"host": "other.example.invalid"}).status_code == 400
    assert f"ERROR django.security.DisallowedHost Bad Request: {CONFIRM_PATTERN}\n" in log.getvalue()
    assert "Invalid HTTP_HOST header: 'other.example.invalid'" in log.getvalue()
    assert KEY not in log.getvalue()


@pytest.mark.django_db
def test_server_error_keeps_its_message_without_the_key(visitor, log):
    error = LookupError(f"no reader for {KEY}")
    with mock.patch("cast.views.newsletter.find_confirmable", side_effect=error):
        assert visitor.get(CONFIRM).status_code == 500
    assert f"ERROR django.request Internal Server Error: {CONFIRM_PATTERN}\n" in log.getvalue()
    assert "LookupError: no reader for [Filtered]" in log.getvalue()
    assert KEY not in log.getvalue()


def test_other_handlers_get_the_unchanged_record():
    record = logging.LogRecord("django.request", logging.WARNING, __file__, 1, "Not Found: %s", (CONFIRM,), None)
    record.request = RequestFactory().get(CONFIRM)
    record.status_code = 404
    assert KEY not in RequestFormatter().format(record)
    assert record.getMessage() == f"Not Found: {CONFIRM}"


def test_long_words_of_the_pattern_stay():
    request = RequestFactory().get("/datenschutzerklaerung/")
    record = logging.LogRecord("django.request", logging.ERROR, __file__, 1, "%s", (request.path,), None)
    record.request, record.status_code = request, 500
    assert RequestFormatter().format(record) == "Internal Server Error: /datenschutzerklaerung/"


def test_other_messages_stay_as_they_are():
    record = logging.LogRecord("example", logging.INFO, __file__, 1, "Sent %d mails", (3,), None)
    assert RequestFormatter("%(message)s").format(record) == "Sent 3 mails"

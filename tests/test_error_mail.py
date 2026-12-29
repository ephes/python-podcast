"""Error mails to ``ADMINS`` carry no personal data (docs/deploy.rst, "Error Mails").

No test sends mail: every message ends in Django's in-memory outbox.
"""

import json
import logging
import os
import subprocess
import sys

import pytest
from django.core import mail
from django.template import Context, Engine
from django.test import RequestFactory
from test_production_sentry import DUMMY_PRODUCTION_ENV, REPO_ROOT

from python_podcast.core.error_mail import PrivateAdminEmailHandler

# Values of the request; none of them may appear in a mail.
PRIVATE = {
    "cookie": "session-cookie-value",
    "csrf": "csrf-cookie-value",
    "peer address": "198.51.100.7",
    "forwarded address": "203.0.113.9",
    "authorization": "bearer-value",
    "form": "reader@example.invalid",
    "password": "form-password-value",
    "upload": "upload-name-value",
    "query": "query-value",
    "referrer": "referrer-value",
}

# Runs the production logging configuration in a fresh process, with the in-memory
# mail backend instead of Mailgun, and prints the mails.
PROBE = """
import json
import sys

import django
from django.conf import settings

django.setup()
settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.utils.log import log_response

mail.outbox = []
private = json.loads(sys.argv[1])
request = RequestFactory().post(
    f"/robots.txt?q={private['query']}",
    {
        "email": private["form"],
        "password": private["password"],
        "file": SimpleUploadedFile(private["upload"], b"x"),
    },
    REMOTE_ADDR=private["peer address"],
    HTTP_X_FORWARDED_FOR=private["forwarded address"],
    HTTP_COOKIE=f"sessionid={private['cookie']}; csrftoken={private['csrf']}",
    HTTP_AUTHORIZATION=f"Bearer {private['authorization']}",
    HTTP_REFERER=f"https://example.invalid/{private['referrer']}",
    HTTP_USER_AGENT="Probe Browser",
)


def failing_view(email):
    try:
        raise KeyError(email)
    except KeyError as error:
        raise ValueError(f"Key (email)=({email}) already exists.") from error


try:
    failing_view(request.POST["email"])
except ValueError as error:
    response = django.http.HttpResponseServerError()
    log_response("%s: %s", response.reason_phrase, request.path, response=response, request=request, exception=error)
print(json.dumps([[m.subject, m.body, [str(a[0]) for a in m.alternatives], m.to] for m in mail.outbox]))
"""


def probe_mail(tmp_path, settings_module):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", "")}
    env.update(DUMMY_PRODUCTION_ENV, DJANGO_SETTINGS_MODULE=settings_module)
    env["DJANGO_CACHE_LOCATION"] = str(tmp_path)
    result = subprocess.run(
        [sys.executable, "-c", PROBE, json.dumps(PRIVATE)],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    [message] = json.loads(result.stdout.strip().splitlines()[-1])
    return message


def test_production_error_mail_helps_debugging_without_personal_data(tmp_path, settings):
    subject, body, alternatives, recipients = probe_mail(tmp_path, "config.settings.production")

    content = "\n".join([subject, body, *alternatives])
    assert [name for name, value in PRIVATE.items() if value in content] == []

    assert recipients == [address for _, address in settings.ADMINS]
    assert subject == "[Python Podcast]ERROR: Internal Server Error: /robots.txt"
    assert "Request: POST /robots.txt\n" in body
    assert "Browser: Probe Browser\n" in body
    assert "in failing_view" in body
    assert body.index("builtins.KeyError") < body.index("builtins.ValueError")


def test_staging_error_mail_goes_to_the_operator_only(tmp_path, settings):
    *_, recipients = probe_mail(tmp_path, "config.settings.staging")

    assert recipients == [address for name, address in settings.ADMINS if name.startswith("Jochen")]
    assert len(recipients) < len(settings.ADMINS)


@pytest.fixture
def admin_logger(settings):
    settings.ADMINS = [("Admin", "admin@example.invalid")]
    logger = logging.Logger("django.request")
    logger.addHandler(PrivateAdminEmailHandler())
    return logger


def logged_mail(logger, *args, **kwargs):
    logger.error(*args, **kwargs)
    [message] = mail.outbox
    return f"{message.subject}\n{message.body}"


@pytest.mark.parametrize(
    ("path", "shown"),
    [
        ("/newsletter/confirm/secret-link-key/", "/newsletter/confirm/[Filtered]/"),
        ("/newsletter/unsubscribe/secret-link-key/", "/newsletter/unsubscribe/[Filtered]/"),
        ("/accounts/confirm-email/secret-link-key/", "/accounts/confirm-email/[Filtered]/"),
        # The user ID also occurs inside the key and, as "e", in the words of the path.
        ("/accounts/password/reset/key/1-secret-1-key/", "/accounts/password/reset/key/[Filtered]-[Filtered]/"),
        ("/accounts/password/reset/key/e-secret-link-key/", "/accounts/password/reset/key/[Filtered]-[Filtered]/"),
        ("/indieweb/webmention/secret-link-key/", "/indieweb/webmention/[Filtered]/"),
        ("/cms/password_reset/confirm/MQ/secret-link-key/", "/cms/password_reset/confirm/[Filtered]/[Filtered]/"),
        ("/users/secret-user/", "/users/[Filtered]/"),
    ],
)
def test_keys_and_users_in_the_path_are_filtered(admin_logger, path, shown):
    request = RequestFactory().get(path)

    content = logged_mail(
        admin_logger, "%s: %s", "Internal Server Error", request.path, extra={"request": request, "status_code": 500}
    )

    assert "secret" not in content
    assert path not in content
    assert f"Internal Server Error: {shown}\n" in content
    assert f"Request: GET {shown}\n" in content


def test_a_path_without_a_matching_url_is_left_out(admin_logger):
    request = RequestFactory().get("/newsletter/confirm/secret-link-key")

    content = logged_mail(admin_logger, "Error: %s", request.path, extra={"request": request, "status_code": 500})

    assert "secret-link-key" not in content
    assert "Internal Server Error: (no matching URL)" in content


def test_an_error_outside_a_request_names_the_place_but_not_the_values(admin_logger):
    try:
        int("reader@example.invalid")
    except ValueError as error:
        content = logged_mail(admin_logger, "Error calling %s (%s)", "receiver", error, exc_info=True)

    assert "reader@example.invalid" not in content.replace('int("reader@example.invalid")', "")
    assert "ERROR: Error in django.request\n" in content
    assert "Logged at: " in content
    assert "builtins.ValueError" in content


def test_a_failing_template_is_named(admin_logger):
    template = Engine(debug=True).from_string("\n{% for a, b in rows %}{% endfor %}")
    try:
        template.render(Context({"rows": [("reader@example.invalid",)]}))
    except ValueError:
        content = logged_mail(admin_logger, "Rendering failed", exc_info=True)

    assert "reader@example.invalid" not in content.replace('("reader@example.invalid",)', "")
    assert "In template <unknown source>, line 2" in content

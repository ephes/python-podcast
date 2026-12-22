"""Error mails to ``ADMINS`` without personal data (docs/deploy.rst, "Error Mails").

Django's own mail lists the whole request: client address, cookies, form data, query
string and user. Exception messages can repeat such values too, for example
PostgreSQL's ``Key (email)=(...) already exists``. This handler starts from nothing
instead and writes only what is named here. The full error message stays in the
server log and in Sentry.
"""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Iterator
from http.client import responses

from django.http import Http404, HttpRequest
from django.urls import ResolverMatch, resolve
from django.utils import timezone
from django.utils.log import AdminEmailHandler
from django.views.debug import SafeExceptionReporterFilter

FILTERED = "[Filtered]"
# URL values that name a person; the reset links carry the encoded user ID next to the key.
PERSONAL_KWARGS = {"username", "uidb36", "uidb64"}


def _resolver_match(request: HttpRequest) -> ResolverMatch | None:
    if request.resolver_match is not None:
        return request.resolver_match
    # A middleware failed before the view was looked up.
    try:
        return resolve(request.path_info, getattr(request, "urlconf", None))
    except Http404:
        return None


def _safe_path(request: HttpRequest, match: ResolverMatch | None) -> str:
    """The path without user names and IDs, keys and tokens (newsletter and password reset links)."""
    if match is None:
        return "(no matching URL)"
    private = [
        re.escape(str(value))
        for name, value in match.kwargs.items()
        if name in PERSONAL_KWARGS or SafeExceptionReporterFilter.hidden_settings.search(name)
    ]
    if not private:
        return request.path
    # Longest first and whole values only: a user ID like "1" can also occur inside the key.
    values = "|".join(sorted(private, key=len, reverse=True))
    return re.sub(rf"(?<!\w)(?:{values})(?!\w)", FILTERED, request.path)


def _exception_lines(exc: BaseException | None) -> Iterator[str]:
    """Type and traceback of the exception and its causes, oldest first, without their messages."""
    chain: list[BaseException] = []
    while exc is not None and exc not in chain:
        chain.append(exc)
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    for exc in reversed(chain):
        yield "\nTraceback (most recent call last):\n"
        yield from traceback.format_tb(exc.__traceback__)
        yield f"{type(exc).__module__}.{type(exc).__qualname__}\n"
        if template := getattr(exc, "template_debug", None):
            yield f"In template {template['name']}, line {template['line']}\n"


class PrivateAdminEmailHandler(AdminEmailHandler):
    def emit(self, record: logging.LogRecord) -> None:
        request = getattr(record, "request", None)
        lines = [f"Time: {timezone.now().isoformat(timespec='seconds')}\n", f"Logger: {record.name}\n"]
        if isinstance(request, HttpRequest):
            match = _resolver_match(request)
            path = _safe_path(request, match)
            title = f"{responses.get(getattr(record, 'status_code', None), 'Error')}: {path}"
            lines += [
                f"Request: {request.method} {path}\n",
                f"Host: {request.headers.get('host', '')}\n",
                f"View: {match.view_name if match else ''}\n",
                f"Browser: {request.headers.get('user-agent', '')}\n",
            ]
        else:
            # The log message can hold any value, so name only where it comes from.
            title = f"Error in {record.name}"
            lines.append(f"Logged at: {record.pathname}:{record.lineno}\n")
        if record.exc_info:
            lines += _exception_lines(record.exc_info[1])
        lines.append("\nThe error message is left out on purpose; it is in the server log and in Sentry.\n")
        self.send_mail(self.format_subject(f"{record.levelname}: {title}"), f"{title}\n\n{''.join(lines)}")

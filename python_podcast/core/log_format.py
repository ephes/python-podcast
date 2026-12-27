"""The log format of production: no secret part of a link (docs/deploy.rst, "Logging")."""

import logging
from copy import copy
from http.client import responses

from django.http import HttpRequest

from python_podcast.core.error_mail import FILTERED, resolver_match


class RequestFormatter(logging.Formatter):
    """Show the status and the URL pattern of a failed request instead of its path.

    Django's messages quote the path, and the referrer when the CSRF check fails. The links of
    the newsletter and of a password reset carry their secret there. The message of an exception
    stays, without the long parts of the path: they are what such a secret looks like.
    """

    def format(self, record: logging.LogRecord) -> str:
        request = getattr(record, "request", None)
        if not isinstance(request, HttpRequest):
            return super().format(record)
        match = resolver_match(request)
        pattern = f"/{match.route}" if match else "(no matching URL)"
        record = copy(record)  # Sentry and the error mail get the original
        record.msg = f"{responses.get(getattr(record, 'status_code', None), 'Request')}: {pattern}"
        record.args = None
        record.exc_text = None
        if record.exc_info:
            record.exc_text = self.formatException(record.exc_info)
            for part in request.path.split("/"):
                if len(part) >= 16:
                    record.exc_text = record.exc_text.replace(part, FILTERED)
        return super().format(record)

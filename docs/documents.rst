Documents and static files
==========================

Document uploads
----------------

Wagtail documents (``wagtaildocs``) are stored in the media bucket and served
from the media origin. ``WAGTAILDOCS_EXTENSIONS`` in
``config/settings/base.py`` limits uploads to formats a browser does not run
as a page on that origin: ``csv``, ``docx``, ``epub``, ``key``, ``odp``,
``ods``, ``odt``, ``pdf``, ``pptx``, ``rtf``, ``txt``, ``xlsx`` and ``zip``.
An ``.html``, ``.svg``, ``.xml`` or ``.js`` upload is rejected as an
unsupported document format, in the admin and in the document chooser; the
upload form lists the supported formats.

Wagtail checks the extension on every save of a document, including a title
change. When the allowlist was introduced (December 2026) production held a
single document, a ``.zip``, so every existing document stays editable. To
allow another format, add its extension to the list; Wagtail compares the
extension case-insensitively and does not look at the file content.

WhiteNoise and the security middleware
--------------------------------------

In production WhiteNoise serves ``/static/`` from
``whitenoise.middleware.WhiteNoiseMiddleware``, listed exactly once and
directly after ``django.middleware.security.SecurityMiddleware``
(``config/settings/production.py``). Static responses therefore get the
headers of ``SecurityMiddleware`` (``X-Content-Type-Options: nosniff``,
``Referrer-Policy``, ``Cross-Origin-Opener-Policy``) and its HTTPS redirect,
but leave before the CSP middleware and carry no CSP header (see
:doc:`csp`). ``tests/test_production_middleware.py`` checks the order.

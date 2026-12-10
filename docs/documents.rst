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

The browser's ``Content-Type`` of an upload is not used: django-storages would
write it to the public object, so ``slides.pdf`` sent as ``text/html`` would be
served as a page. The document form (``WAGTAILDOCS_DOCUMENT_FORM_BASE``,
``python_podcast/core/document_forms.py``) sets it from the extension instead
with a fixed table per allowed extension (``application/octet-stream`` for
``key``), looked up by the same final suffix Wagtail checks. Documents keep the inline disposition, so a PDF still opens in
the browser.

Wagtail checks the extension on every save of a document, including a title
change. The bulk upload's edit forms carry no file field; there the form drops
that check's error (the file was checked when it was uploaded, or is not
changed) instead of failing with a server error. This matters when the bulk
upload stages a file because another field failed, e.g. a submitted title
over 255 characters. Staged files are checked against the allowlist when they
are uploaded; production held no staged upload when the allowlist was
introduced. When the allowlist was introduced (December 2026) production held a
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

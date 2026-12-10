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

Wagtail checks the extension case-insensitively and does not look at the file
content. When the allowlist was introduced (December 2026) production held a
single document, a ``.zip``, and no staged bulk upload, so every existing
document stays editable.

The stored ``Content-Type``
~~~~~~~~~~~~~~~~~~~~~~~~~~~

django-storages would write the browser's ``Content-Type`` header to the
public object, so ``slides.pdf`` sent as ``text/html`` would be served as a
page. ``CustomS3Boto3Storage`` (``python_podcast/core/storage.py``) sets the
type of every object under ``documents/`` (Wagtail documents) and
``wagtail_uploads/`` (files the bulk uploaders of documents and images
stage) from the table
``UPLOAD_CONTENT_TYPES``, by the last suffix of the stored name. A suffix that
is not in the table, such as ``key``, gets ``application/octet-stream``.
Because the storage sets it on every write, the type also holds when Wagtail
copies a staged upload into ``documents/``. No ``Content-Disposition`` is set,
so a PDF still opens in the browser. A staged image is written as
``application/octet-stream`` too; Wagtail only reads it back to create the
image under ``original_images/`` and then deletes it. Other media (audio,
images, renditions) keep the django-storages default. A name the storage had
to reduce to a bare suffix and then rename on a collision (e.g. two uploads
named ``🎙.pdf``) also ends up as ``application/octet-stream``: it downloads
instead of opening inline, which is safe. Wagtail's extension check sees no
extension in such a stored name (``.pdf`` or ``.pdf_<random>``), so the
document's edit form accepts a change only together with a new file; give
uploads a name with at least one ASCII letter or digit before the suffix.

Bulk uploads
~~~~~~~~~~~~

Wagtail checks the extension on every save of a document, including a title
change. The bulk upload's edit forms carry no file field, and Django would
answer the check's error on that missing field with a server error. The
document form base (``WAGTAILDOCS_DOCUMENT_FORM_BASE``,
``python_podcast/core/document_forms.py``) drops that one error in forms
without a file field: a staged file was checked when it was uploaded (an
upload with a file error is rejected before it is staged), and an existing
document's file is not changed there. A file is staged when another field of
the upload fails, e.g. a submitted title over 255 characters.

Adding a format
~~~~~~~~~~~~~~~

Add the extension to ``WAGTAILDOCS_EXTENSIONS`` and its type to
``UPLOAD_CONTENT_TYPES``; ``tests/test_document_extensions.py`` fails when an
allowed extension other than ``key`` has no fixed type. Never add a type a
browser runs as a page (HTML, SVG, XML, JavaScript).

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

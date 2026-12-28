Content Security Policy (report-only)
=====================================

Every response of the Django views (pages, feeds, admin) carries a
``Content-Security-Policy-Report-Only`` header built by Django's
``ContentSecurityPolicyMiddleware`` from ``SECURE_CSP_REPORT_ONLY`` in
``config/settings/base.py`` (PP-6). Static files served by WhiteNoise and the
HTTP-to-HTTPS redirects of ``SecurityMiddleware`` are answered before the
middleware and carry no header (WhiteNoise sits directly after
``SecurityMiddleware``, see :doc:`documents`). Browsers **block nothing** under this
policy; they report what it would block. The site sets no enforcing policy
(``SECURE_CSP`` stays empty). A view that sets its own
``Content-Security-Policy`` header keeps it; the middleware does not overwrite
it.

The first policy:

* ``default-src 'self'``, ``object-src 'none'``, ``base-uri 'self'``,
  ``form-action 'self'``;
* ``frame-ancestors 'self'`` (the Wagtail page preview frames the site from its
  own origin; ``X-Frame-Options: DENY`` still applies);
* scripts from the site (the theme and player bundles from the Vite manifests
  live under ``/static/``), ``https://plausible.io`` (bootstrap5 theme) and
  ``https://cdn.podlove.org`` (Podlove Web Player). One inline script is allowed by its
  hash, the color mode of cast-bootstrap5 that runs before the first paint
  (``cast_bootstrap5.csp.COLOR_MODE_SCRIPT_HASH``, computed from the installed script),
  and the same for cast-svelte and cast-vue
  (``COLOR_SCHEME_SCRIPT_HASH`` in ``cast_svelte.csp`` and ``cast_vue.csp``).
  Every other inline ``<script>`` block is reported;
* ``script-src-attr`` allows exactly one inline event handler by its hash,
  ``onload="this.media='all'"``, which the theme base templates use to load
  stylesheets without blocking the first paint. A test checks that the theme
  base templates use no other handler;
* styles from the site and the Podlove CDN, inline styles allowed (the pp theme
  inlines the critical player CSS);
* images from the site, ``data:`` and any ``https:`` source (cover images on
  CloudFront, comment and webmention avatars);
* media from the site, the CloudFront domain (``CLOUDFRONT_DOMAIN``) and the
  S3 bucket host of ``MEDIA_URL``;
* fonts from the site, ``data:`` and the Podlove CDN; connections to the site,
  Plausible, the Podlove CDN and the media hosts; frames from the site and the
  Podlove CDN.

Lighthouse counts reports as an issue, so the public pages must not cause any; a test
checks them in both themes. Scripts belong in static files, data for them in a
``json_script`` block. Nonces are no option: visitors who are not logged in share the same
stored HTML (:doc:`guest_pages`). The e-mail settings of allauth and the page after posting
a comment without JavaScript still have an inline script. The popup of the Podlove
Subscribe Button compiles its templates in the browser, so a click on "Subscribe" causes
one ``eval`` report.

The Wagtail admin uses inline scripts. Editors therefore cause reports with
``document=<host>/cms/``; they do not mean the public site is affected.

Reports
-------

``report-uri`` points to ``/csp-report/`` (``python_podcast.core.csp``,
adapted from the homepage project). The endpoint accepts POSTs only, is
CSRF-exempt, refuses bodies over 16 KiB with ``413`` and invalid JSON with
``400``, and handles at most five reports per request. It understands the
classic ``application/csp-report`` object with a nested ``csp-report`` object
and the ``application/reports+json`` Reporting API array, including an empty
array. An unsupported media type receives ``415`` and a body with the wrong
shape ``400``, before either can consume the log budget. Accepted requests
receive ``204``.

Each report becomes one WARNING line on the ``python_podcast.csp`` logger
(the gunicorn journal in production)::

    CSP report-only violation directive=script-src-elem blocked=https://cdn.example document=python-podcast.de/show/ source=python-podcast.de/static/:12

The line holds the directive, the blocked origin (or a keyword such as
``inline``, ``eval`` or ``data``) and where the violation happened. Directive
names, violation keywords and non-HTTP(S) schemes come from fixed allowlists;
anything else is logged as ``other``, missing fields as ``-``.

URLs can carry secrets (newsletter confirmation and unsubscribe tokens,
allauth confirmation and reset keys). For documents and source files on the
endpoint's own origin, a fixed allowlist keeps the first path segment of known
routes, for example ``python-podcast.de/show/`` or
``python-podcast.de/static/``. The admin URL is not on the list. Other paths,
external documents and source files, and blocked HTTP(S) resources are logged
as origins only. User info, query strings and fragments are never logged.

Each worker process logs at most ``CSP_REPORT_LOG_LIMIT_PER_MINUTE`` reports
per minute (default 30); one notice marks the rest of that worker's minute as
suppressed. The budget is counted in memory, so the endpoint never writes to
the cache or the database, and a report opens no database connection.

Reading the reports on staging or production::

    journalctl -u python-podcast --since today | grep 'CSP report-only'

Next steps
----------

Collect reports for a while, add missing sources, move the remaining inline scripts to
static files, then copy the directives that produce no legitimate
reports into ``SECURE_CSP`` to enforce them. Enforcing is a separate change.

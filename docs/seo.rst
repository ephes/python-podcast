Canonical links and sitemap
===========================

Search engines should index each page of the ``pp`` theme under one URL
(issue #27). The theme and ``/sitemap.xml`` follow these rules.

Canonical links
---------------

Every page the ``pp`` theme renders for a show has exactly one
``<link rel="canonical">``:

* posts and episodes point to their absolute detail URL, without query
  parameters such as ``utm_source``;
* the episode list points to itself. Follow-up pages (``?page=2``) point to
  themselves with only the ``page`` parameter, page 1 points to the list
  without parameters. Filtered lists point to the unfiltered list: a filter
  counts when its form widget reads a non-empty value, as the filterset does
  (the last value of a repeated parameter), including the facets
  (``tag_facets``, ``category_facets``, ``date_facets``, which robots.txt
  closes to crawlers), the date range (``date_after``, ``date_before``),
  ``search`` and the ordering ``o``. Tracking parameters are ignored;
* the episode transcript ``/<show>/<episode>/transcript/`` points to itself.
  The same transcript is also reachable as ``/transcripts/html/<pk>/``
  without an episode. The ``pp`` theme renders that URL with
  ``noindex, follow`` and without a canonical link, because it has no episode
  to point to.

Page and episode canonicals use the hostname of the Wagtail ``Site``. The
transcript canonical uses the request host, like the "View transcript" link on
the episode page.

The flat pages (about, impressum, privacy policy) are Django templates outside
the show and carry no canonical link.

Robots directive
----------------

A show's ``noindex`` setting (Wagtail's Promote tab) applies to the show,
its posts and episodes and their transcripts.

Sitemap
-------

``/sitemap.xml`` (``python_podcast.core.sitemaps``, built on
``wagtail.contrib.sitemaps``) lists the live, public pages of the requested
site, without

* shows with ``noindex`` and everything below them,
* drafts and pages behind a password or login restriction,
* pages whose URL a Django route serves instead of Wagtail. The site root
  ``/`` redirects to ``/show/`` and is therefore not listed.

Entries use the hostname and port of the Wagtail ``Site``. Check them after a
deploy: the site settings in Wagtail (Settings → Sites) must name
``python-podcast.de`` with port 443, otherwise the sitemap lists wrong URLs.

``robots.txt`` names the sitemap on the same host:
``Sitemap: https://python-podcast.de/sitemap.xml``.

Search Console
--------------

Which URLs Google actually reports as duplicates without canonical is only
visible in the Search Console. After the deploy, submit
``https://python-podcast.de/sitemap.xml`` there and check the page indexing
report again after a few weeks.

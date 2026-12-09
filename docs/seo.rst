Canonical links and sitemap
===========================

Search engines should index each page of the show under one URL
(issue #27). The site's default theme ``bootstrap5`` (what crawlers see), the
``pp`` theme and ``/sitemap.xml`` follow these rules.

Canonical links
---------------

Every page the ``bootstrap5`` and ``pp`` themes render for a show has exactly
one ``<link rel="canonical">``:

* posts and episodes point to their absolute detail URL, without query
  parameters such as ``utm_source``;
* the episode list points to itself. Follow-up pages (``?page=2``) point to
  themselves with only the ``page`` parameter, page 1 points to the list
  without parameters. Only ``page`` and tracking parameters (``utm_*``,
  ``gclid``, ``fbclid``, ``msclkid``, ``mc_cid``, ``mc_eid``) are allowed for
  that; a list with any other parameter, even an empty one, points to the
  unfiltered list. That covers the facets (closed to crawlers in robots.txt),
  the date range, searches and orderings;
* the episode transcript ``/<show>/<episode>/transcript/`` points to itself.
  The same transcript is also reachable as ``/transcripts/html/<pk>/``
  without an episode. Both themes render that URL with ``noindex, follow``
  and without a canonical link, because it has no episode to point to.

``bootstrap5`` comes from cast-bootstrap5. For the list and transcript rules,
two templates in ``python_podcast/templates/cast/bootstrap5/`` extend its
templates: ``blog_list_of_posts.html`` and ``transcript.html``. The list URL comes from the
``pp_list_canonical_url`` tag (``python_podcast/pp/templatetags/pp_seo.py``)
in both themes.

All canonical links use the hostname of the Wagtail ``Site``.
``python-podcast.com`` and ``pythonpodcast.de`` serve the site without a
redirect and fall back to the default site, so their pages name
``python-podcast.de`` as canonical.

The flat pages (about, impressum, privacy policy) are Django templates outside
the show and carry no canonical link.

Robots directive
----------------

A show's ``noindex`` setting (Wagtail's Promote tab) applies to the show,
its posts and episodes and their transcripts. ``pp`` writes ``index, follow``
on indexable pages, ``bootstrap5`` writes no robots tag there.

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

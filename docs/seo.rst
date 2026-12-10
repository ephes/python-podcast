Canonical links and sitemap
===========================

Search engines should index each page of the show under one URL
(issue #27), and podcast apps should find the podcast feed from the site
address. The site's default theme ``bootstrap5`` (what crawlers see), the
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

Feed autodiscovery
------------------

Podcast apps and feed readers that are given the site address
(``https://python-podcast.de/show/``) look for
``<link rel="alternate">`` in the page head and usually take the first one.
The blog feed ``/show/feed/rss.xml`` has no enclosures, so it must not come
first. Every page of a show in ``bootstrap5`` and ``pp`` (list, posts,
episodes, transcripts; in ``bootstrap5`` also the subscribe page
``/show/feed/``) lists, in this order:

#. the podcast feed in MP3 (``/show/feed/podcast/mp3/rss.xml``),
#. the podcast feed in M4A (``/show/feed/podcast/m4a/rss.xml``),
#. the blog's RSS feed (``/show/feed/rss.xml``),
#. the blog's Atom feed (``/show/feed/atom.xml``).

MP3 comes first on the assumption that every episode has an MP3 file (on
2026-12-10 all four podcast feeds had the same 68 episodes); an episode
without one is only in the feeds of its other formats.

A blog that is not a podcast lists only its RSS and Atom feeds. Shows whose
feeds are not public get no autodiscovery links in the head and no feed
section in the ``pp`` list header: the tag applies the feed routes' own
lookup and requires it to find the show being rendered. Shows with a view
restriction or a slug that another live blog on the site shares (the routes
answer 404 or serve the other blog), unpublished shows and shows with a
non-ASCII slug (which the routes cannot address) are left out. Other feed
links of the themes (the “Feeds” button of ``bootstrap5``'s navigation) are
unchanged. The OGA and
Opus feeds stay reachable from the subscribe page but are not announced:
MP3 plays everywhere, M4A is the smaller alternative. The links come from the
``pp_feed_alternates`` tag (``python_podcast/pp/templatetags/pp_seo.py``),
rendered by ``templates/cast/_feed_alternates.html`` in the ``additionalheaders``
block of ``bootstrap5`` and the ``feed_alternates`` block of ``pp``. Like the
canonical links, they use the hostname of the Wagtail ``Site``. Enhanced
navigation takes the destination's feed links over
(``docs/enhanced_navigation.rst``, also for the open gap with htmx history
entries).

The list header of ``pp`` links the MP3 podcast feed and the subscribe page
``/show/feed/`` under “Abonnieren”. ``pp`` has no subscribe page template of
its own, so django-cast renders that page in its ``plain`` theme.

cast-bootstrap5 itself writes no alternate links; the project template adds
them. Once the theme does, drop the include from
``templates/cast/bootstrap5/base.html`` so the links are not listed twice.

Check after a deploy::

    curl -s https://python-podcast.de/show/ | grep 'rel="alternate"'

The first match must be the MP3 podcast feed.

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

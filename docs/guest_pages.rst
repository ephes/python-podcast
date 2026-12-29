Pages for guests from memory
============================

Visitors who are not logged in get finished pages from the memory of the web processes. The package
`wagtail-guestcache <https://github.com/ephes/cast_hosting/tree/main/packages/wagtail-guestcache>`_
does this; its README explains the rules. ``config/settings/production.py`` turns it on at the end of
the file, for staging and production. Local development and the tests run without it.

What it does
------------

- A page for guests is rendered from a request without cookies, referrer, browser, language, address and
  unknown parameters, so nothing about a visitor can get into it. Requests with a session, and all
  that nobody listed, go to Django as before.
- Triggers in PostgreSQL report each change of the content when it is committed, also from the task worker, timers
  and SQL by hand. The next request gets the new page. A comment throws away only its own page.
- Each web process has its own pages, at most 32 MB, and a restart begins empty.

Listed views are the Wagtail pages, django-cast's feeds, feed pages, transcripts and chapters, and
about, imprint and privacy policy. The IndieWeb tables do not count: strangers write some of them, and no page shows them.

What visitors notice
--------------------

- The link from a post back to the list leads to its first page; it no longer knows where the visitor came from.
- Forms on these pages carry no CSRF token. Whoever is not logged in needs none if the browser says that the form
  comes from this site. Logged-in users need it as before.
- A comment form can be sent for a day after the page was rendered (``COMMENTS_TIMEOUT``).
- Browsers and feed readers ask each time and get a short ``304`` if nothing changed.

Switch it off
-------------

Set ``DJANGO_GUESTCACHE=False`` in the environment of the site and restart the web unit, or deploy a version with
``default=False`` in ``config/settings/production.py``. A line added to ``.env`` by hand lasts only until the
next deploy, which writes that file anew. Every page is then rendered for its visitor. The triggers stay
in the database and do no harm, also with older versions.

The rules for forms stay as they are: guests need no CSRF token if the browser says that the form comes from this
site, and a comment form can be sent for a day. Visitors still have pages without a token open at that moment, and
with Django's own rules choosing a theme or sending a comment from them would end in an error 403 or an expired form.
To take the package out for good, or to deploy a version from before the cache, switch the cache off first and
wait a day.

``migrate`` creates and checks the triggers. While one is missing, the cache stays off and the journal says so
(``guestcache: pages are not cached``).

See how it works
----------------

Answers for guests carry ``X-Guestcache: hit`` or ``miss``. Without this header Django answered as before. Every quarter
of an hour each web process writes its counters::

    journalctl -u python-podcast | grep "guestcache:"

``cleared by`` names the tables whose changes emptied the cache. A table that is often there and that no page shows
belongs in ``IGNORED_TABLES``. ``pass header`` names request headers that nobody listed yet.

After restoring a dump into the running database, restart the web unit: a restore fires no triggers.

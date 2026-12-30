Deploy
========

Staging and production deployments run through ops-control (SOPS-backed).

Registration
------------

Registration is closed by default in all environments. Set
``DJANGO_ACCOUNT_ALLOW_REGISTRATION=true`` in the deployment environment only
when public signup is intended. An unset value or ``false`` keeps signup closed.

Deployment Commands
-------------------

Deploy to staging via ops-control::

    just deploy-staging

Deploy to production via ops-control::

    just deploy-production

The recipes invoke ``just deploy-one python_podcast staging`` or
``just deploy-one python_podcast production`` inside ``OPS_CONTROL``.
ops-control deploys both hosts with pyinfra (``just pyinfra-check
python_podcast <host>`` shows the plan first); there is no Ansible path and no
bootstrap step. Update the controller before deploying.

``PROJECTS_ROOT`` defaults to this checkout's parent. The dispatcher selects
``$PROJECTS_ROOT/python-podcast``: keep that checkout name or explicitly select
the parent of the intended ``python-podcast`` source. Inspect the source status
and diff first: uncommitted local changes are included in deployment.
``PROJECTS_ROOT`` and ``SOPS_AGE_KEY_FILE`` are forwarded, with spaces
supported.

Hosts and Site Names
--------------------

The SSH host name is not the site name. Check a deploy under the site name:

.. list-table::
   :header-rows: 1

   * - Host
     - SSH (``root@``)
     - Site
   * - staging
     - ``staging.wersdoerfer.de``
     - ``https://python-podcast.staging.django-cast.com``
   * - production
     - ``wersdoerfer.de``
     - ``https://python-podcast.de``

``staging.python-podcast.de`` and ``staging.wersdoerfer.de`` are old names:
an old ``django_cast`` Traefik route on staging answers them with 502.
``ALLOWED_HOSTS`` holds the site name and ``localhost`` (ops-control
``python_podcast_django_allowed_hosts``). A request sent straight to the app
port with one of the two old names as ``Host``, or without its own ``Host``
header (curl then sends ``127.0.0.1:<port>``), fails with ``DisallowedHost``
and reaches Sentry as an error; through Traefik the old names get its 502.
A probe on the host itself sets the site name as ``Host`` header and
``X-Forwarded-Proto: https``, as Traefik does.

After a deploy, check the public pages with::

    just smoke staging      # or: just smoke production

It requests ``/show/``, the MP3 podcast feed, ``/accounts/login/``,
``robots.txt`` and ``sitemap.xml`` under the site name and fails unless each
answers 200.

Ops-control Prerequisites
-------------------------

* An updated ops-control clone (``OPS_CONTROL``, default ``~/projects/ops-control``)
* SOPS age key configured (``SOPS_AGE_KEY_FILE``, default ``~/.config/sops/age/keys.txt``)
* ``PROJECTS_ROOT`` selecting the parent of the intended ``python-podcast`` source
* ``just`` and ``uv`` installed locally

Dependency Updates
------------------

``uv.lock`` pins exact versions and Git commits. django-cast tracks ``develop``
and can therefore include unreleased changes. Refresh within the constraints in
``pyproject.toml`` with ``uv lock --upgrade`` and ``uv sync --locked``; use
``uv lock --upgrade-package django-cast`` for a focused Cast update.

``[tool.uv]`` in ``pyproject.toml`` overrides the docutils version because the
locked Sphinx and sphinx-rtd-theme still cap it below the security fixes of
0.23.1. docutils belongs to the ``dev`` group and is not installed on staging
or production. After raising it, build the docs with ``uv run --locked
sphinx-build -b html docs <output>``. Remove the override only once Python 3.12
support ends and both Sphinx 9.2 and sphinx-rtd-theme 3.1.1 or newer are locked;
with either one older, uv would return to a vulnerable docutils.

After a django-cast or Wagtail update, check whether its release notes ask for
``update_index``: a deploy does not run it (`Search Index`_).

Run isolated migration checks in Bash or Zsh::

    (
        export DATABASE_URL=sqlite:///:memory:
        export LEGACY_DATABASE_URL=sqlite:///:memory:
        export DJANGO_SETTINGS_MODULE=config.settings.test
        uv run --locked python manage.py makemigrations --check --dry-run
        uv run --locked python manage.py migrate --noinput
    )

Run the test suite against a disposable PostgreSQL server, as CI does, with
two distinct databases for the two aliases (for example
``DATABASE_URL=postgres://postgres@localhost:5432/python_podcast`` and
``LEGACY_DATABASE_URL=postgres://postgres@localhost:5432/python_podcast_legacy``)
and ``DJANGO_SETTINGS_MODULE=config.settings.test``::

    uv run --locked pytest --create-db -m "not e2e"

The row-lock tests in
``python_podcast/pp/tests/test_convert_show_notes_command.py`` need
PostgreSQL and fail on SQLite.

Default pytest discovery includes both ``python_podcast`` and ``tests`` and
excludes browser tests through the existing marker setting. Add future test
roots to ``testpaths``. Browser tests need ffmpeg and the browser matching the
locked Playwright version; install it with ``uv run --locked playwright install
chromium`` and run ``just test-e2e``. Before deploying, also check the new frozen
environment with production settings and ``migrate --plan`` against PostgreSQL,
and retain a fresh database backup and the previous commit/lock for rollback.

Server Processes
----------------

On the servers, a parent process loads the site, calls a few pages once and then forks the
four gunicorn workers, which share that memory. ops-control lists the pages (``PRELOAD`` in
``pyinfra_support/python_podcast.py``); add one there when the site gets a new kind of page. What this means for the code:

* Whatever a module or a page opens before the fork must not be used by several processes. Database
  connections and other sockets are closed after the warm-up. A **thread** started while the site
  loads would exist only in the parent: start threads with the first request.
* New code needs a restart of the unit, which every deploy does. ``systemctl reload`` does not exist, and
  a ``SIGHUP`` restarts the whole site.
* During a restart visitors wait for a few seconds; they get no 502.
* The warm-up reports nothing to Sentry and sends no error mail. Its result is in the journal:
  ``journalctl -u python-podcast -g "warmed up"``.

Switching it off and the details: ops-control ``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Preloading".

Scheduled Publishing
--------------------

``python-podcast-publish-scheduled.timer`` runs Wagtail's ``publish_scheduled`` every five
minutes on both hosts. It publishes episodes and posts at their "Go live" time and withdraws pages
at their expiry time. It pauses while a deploy is unfinished, also after one that
failed, until the next deploy succeeds.

Staging does not publish what was scheduled on production: every start of the site there
withdraws all approved go-live times. After a deploy to staging, schedule a test page
again. Details, checks and removal: ops-control
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Scheduled Publishing Timer".

Search Index
------------

Wagtail puts a page into the search index as soon as it is saved, and removes it when
it is deleted. A deploy does not rebuild the index; ``python-podcast-search-index.timer``
does that daily at 06:20 UTC on both hosts.

**When updating django-cast or Wagtail**, look in the release notes (django-cast:
"Upgrade actions") for ``update_index``. If they ask for it, start the timer's service
once on each host after the deploy, otherwise searches miss the new fields until the
next morning::

    ssh root@staging.wersdoerfer.de systemctl start python-podcast-search-index.service
    ssh root@wersdoerfer.de systemctl start python-podcast-search-index.service

The command returns when the rebuild is done and fails if the rebuild failed. Details:
ops-control ``docs/PYINFRA.md``, "Search index of the Wagtail sites".

Database Connections
--------------------

``CONN_MAX_AGE`` (60 seconds, environment variable of the same name) and
``CONN_HEALTH_CHECKS`` keep one PostgreSQL connection per gunicorn worker and database
worker open and check it before reuse. Two more settings go together:

* ``server_side_binding`` and ``prepare_threshold`` (``POSTGRES_OPTIONS`` in
  ``config/settings/base.py``, so development and tests use them too): a connection
  prepares a query when it runs it for the third time, and PostgreSQL can then keep
  its plan.
* ``ATOMIC_REQUESTS = False``: with it, every 404 would roll back, and psycopg then
  drops all prepared statements of the connection. Views do not get a transaction for
  free; code that writes more than one row or locks rows opens ``transaction.atomic()``,
  as django-cast, Wagtail and the other packages do.

If a migration changes the type of a column, a process that has prepared a query on it
fails with ``cached plan must not change result type`` until it opens a new connection.
A deploy restarts the web and the worker process after it has migrated. After a migration
by hand, restart ``python-podcast`` and ``python-podcast-db-worker``. A connection pooler
in front of PostgreSQL has to support prepared statements (PgBouncer from 1.22).

Editor contributor creation
---------------------------

The django-cast update from ``580c9c95`` to ``b55e2c98`` adds
``POST /api/editor/contributors/`` without a schema or settings change.
The pipeline's editor needs Wagtail admin access and ``cast.add_contributor``
to create a missing speaker. Scoped tokens also need ``write``. Existing
contributors can still be assigned without the add permission.

For a live check, use a unique synthetic slug and display name. Verify the
filtered list is empty before posting, require HTTP 201 and confirm the new
ID with a second filtered GET. Remove only the unused test snippet matching
that ID, slug and name through the site management shell, then confirm the
filtered list is empty again. No episode or audio request is necessary.
To roll back, redeploy the previous lockfile. Existing snippets remain usable.

Editor audio uploads
--------------------

The pipeline checks diarization support by posting the collection and mode
without a file to ``/api/editor/media/audios/``. The expected response is
HTTP 400 with a missing-file error. Since the November upgrade, this probe
could consume a two-hour cache lease, causing the MP3 request to receive
HTTP 429 while still sending data. django-cast ``580c9c95`` checks for the
file before taking a lock.

Production and staging each run on a single host. The workers on each host
share ``CAST_MEDIA_UPLOAD_LOCK_DIR`` under ``DJANGO_CACHE_LOCATION/upload-locks``.
The OS releases the per-user lock when processing finishes or the worker
exits. Leave the empty files in place. A 429 indicates concurrent audio or
video processing. After an interrupted response, check the audio list before
retrying to avoid duplicate uploads. Revisit locking before distributing
workers across hosts.

This relock from ``3a59ca70`` also brings the intervening gallery, transcript,
disk-backed video upload and media maintenance changes. No migration or
environment change is needed. Roll back by redeploying ``2fa1d6e`` with its
previous lockfile when uploads are idle.

Podcast Feed Check
------------------

``manage.py podcast_feed_check`` reads the episodes the podcast feeds list
(live, public, with an audio that has at least one file; the checks and the
duration fill skip all others) and reports, per podcast and episode, a missing
duration (empty ``itunes:duration`` in every audio feed and ``"duration":
null`` in the player), enclosures without URL or with a size of 0, an empty
podcast author (django-cast also uses it as the item author of every episode,
because its default feed repository, used here, keeps only the owner's
username), iTunes artwork that is missing, not JPEG/PNG or not a square of
1400 to 3000 pixels, and episodes without any cover image.
By default it checks every public, live podcast and exits non-zero on problems.
The check is read-only unless you pass ``--fill-missing-durations --apply``.
For a single show, use ``--podcast SLUG`` or ``--podcast-id ID``. If several
public, live shows share a slug, the command stops before checking media and
lists their Wagtail page IDs. Repeat the command with the intended page ID.
The same selector applies to the check, duration preview and repair.

After replacing audio under the same file name, run
``manage.py podcast_feed_check --podcast SLUG --verify-enclosure-sizes``.
The default check trusts a valid size cached for the current name. Verification
asks storage for the size once per distinct audio object in the selection,
including objects with no cached size. It reports both byte counts on a
mismatch and distinguishes a missing object from unavailable size metadata.
Each finding causes a nonzero exit. The check leaves the size cache untouched,
does not download audio and cannot be combined with ``--apply``.

Run it on the host as the ``python-podcast`` user
in the site directory (the settings read the site ``.env`` themselves), first
on staging, then on production. Pass the settings module of the host's units
(``DJANGO_SETTINGS_MODULE`` in the site ``.env``: ``config.settings.staging``
on staging, ``config.settings.production`` on production): without it
``manage.py`` falls back to ``config.settings.local``, which would write to
the same database but retire a different feed cache::

    sudo -u python-podcast .venv/bin/python manage.py podcast_feed_check --settings=config.settings.production

``--fill-missing-durations`` lists the audios without a duration that would be
probed; add ``--apply`` to run django-cast's ffprobe duration probe on them
and store the result. The probe reads the file through its public media URL,
so ffprobe on the host must reach CloudFront. A write is skipped when the
audio was edited during the probe. Each stored duration retires the cached
feed responses. The default artwork check reads the image header. Before publication,
use ``podcast_feed_check --deep-artwork`` to also decode the pixels. It accepts
up to 64 MiB of input per original and decodes only square JPEG or PNG images
from 1400 to 3000 pixels. Use a single-frame cover. The deep check also
verifies PNG chunk checksums, the palette of indexed PNGs and the exact PNG pixel data length, and reports animated images.
It catches covers cut off before their end. A JPEG whose scan data was damaged
inside the file while its end marker survived can decode without an error
(Pillow fills the missing pixels), so the deep check does not detect it.
A decoding failure, an oversized file or a storage
read failure is reported as a feed problem with a nonzero exit status.
Record the run (problems before,
audios filled, problems after) in the deploy record below.

2026-12-30 many photos in "Post photos" (staging)
-------------------------------------------------

The page "Post photos" of the CMS stays off here, so nothing changes for editors yet. If it is switched on one day, a click on
"Publish" or "Save as draft" no longer gets lost in Safari while photos are still uploading.

Deployed on 2026-12-30 at 15:51 to staging with ``just deploy-one python_podcast staging``: ``546c8ba``, before ``9ce88b4``. django-cast ``001b0e0f``
to ``d2da579f``, no migration. The conversion service stays on. The web server and the worker there now also run with
``MALLOC_MMAP_THRESHOLD_=131072``, which gives the memory of large photos back (ops-control,
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Memory of Photos"). Production was not touched.

Tried in a test VM with the settings of staging, but with the page switched on, and 30 invented photos of 12 megapixels
(JPEG and HEIC) in one post: all 20 taps in WebKit and all 20 clicks in Chromium arrived, and the published post had its 30 photos once and in the right order.

Verified on staging, without an upload: 168 page views in Chromium and WebKit on phone and desktop width, feeds with the same GUIDs, an episode plays in the five themes,
``/cms/photos/`` leads to the login, no errors in the journal, no new files in the media bucket, ``just smoke`` passes. All 357
requests during the deploy were answered with 200, the slowest after 8.7 seconds.
Rollback: deploy ``9ce88b4`` to staging; no database step.


2026-12-30 newest month first in the filter
-------------------------------------------

The filter by month begins with the newest month again in the Web Components theme, which had turned the list around once more
since django-cast sorts the months itself. In the Bootstrap 5 theme the search window does so, too, when it was opened on a list
of a single month. cast-webcomponents ``a1d48e50`` to ``b5476db3``, cast-bootstrap5 ``ec183350`` to ``8db43bf8``. No migration.

Deployed on 2026-12-30 with ``just deploy-one python_podcast <host>``:

* 11:48 to staging: ``9ce88b4`` of the main branch, with the conversion service.
* 11:51 to production: ``b5965d4`` with nothing but the two themes changed (``pyproject.toml`` and ``uv.lock``), django-cast stays at
  ``c015611e``. The main branch was not deployed there. The commit is local (``55e643d``): to build it again, check out ``b5965d4``, set the
  revision of cast-webcomponents in ``pyproject.toml`` and run
  ``uv lock --upgrade-package cast-webcomponents --upgrade-package cast-bootstrap5``; ``uv.lock`` then has to name
  ``8db43bf8`` for cast-bootstrap5, not a later commit.

Verified on both hosts in Chromium and WebKit: order of the months in the five themes and in the search window, pages as before, the
ten feeds have the same 69 GUIDs and files, an episode plays, no errors in the journal, ``just smoke`` passes. All 539 requests
during the two deploys were answered with 200, the slowest after 7.5 seconds on staging and 4 on production.
Rollback: deploy ``b5965d4`` to production, ``2b47f63`` to staging; no database step.


2026-12-30 production: the versions of 2026-12-29 together
----------------------------------------------------------

``b5965d4`` brings everything that was tried on staging since ``2174768`` to production, see the entries below: django-cast
``6546bb1e`` to ``c015611e`` and the five themes of ``e6b042d``. Migrations ``cast.0108`` to ``cast.0112`` (help texts, two
empty columns, two empty tables). "Post photos", the conversion of videos, Mediahelm and the upload of audio to Voxhelm are off.

Deployed ``b5965d4`` on 2026-12-30 at 11:25 to production with ``just deploy-one python_podcast production``, after a fresh
database backup (Echoport run 9760), which was read back completely. The later commit ``2b47f63`` was not deployed there.
Verified on production: the ten feeds have the same 69 GUIDs and files as before; list, episode, transcript, page 2, search and
an episode with comments in the five themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways
scrolling. An episode plays in every theme and goes on after a link within the site. No new files in the media bucket, no
errors in the journal, ``just smoke`` passes. All 245 requests during the deploy were answered with 200, the slowest after 4.3
seconds.
Known: in the Web Components theme the filter lists the oldest month first, since django-cast sorts the months itself. The
filter works. Repaired the same day, see above.
Rollback: deploy ``2174768``; no database step. The earlier version was tried on a local copy with ``cast.0112``: public pages,
feeds, and editing, publishing and deleting in the CMS. Do not migrate back while the newer version serves pages.


2026-12-29 image sizes made again in the background (staging)
-------------------------------------------------------------

``b5965d4`` relocks django-cast from ``c8c78b98`` to ``c015611e``: image sizes that are listed without a file are made again in the
background, and the editor API stores a finished transcript only for the recording it was made from. Migration ``cast.0112``
adds an empty column. The page "Post photos" of the CMS stays off (``CAST_POST_PHOTOS``).

Deployed ``b5965d4`` on 2026-12-29 at 22:46 to staging with ``just deploy-one python_podcast staging``, after a dump of the
database. In production since 2026-12-30.
Verified on staging: the ten feeds have the same 69 GUIDs and files as before. In the five themes at 390 and 1280 px in Chromium
and WebKit search and filter work, an episode plays and goes on after a link within the site, and the transcript opens. No
errors in the journal, ``just smoke`` passes. No request failed while the site was deployed.
Rollback: deploy ``20897c9``; the empty column can stay.


2026-12-29 image sizes without a file (staging)
-----------------------------------------------

``20897c9`` relocks django-cast from ``d170b084`` to ``c8c78b98``: an image size that is listed in the database without a file no
longer leads to an error 500. Migration ``cast.0111`` adds an empty table for the page "Post photos" of the CMS, which stays
off (``CAST_POST_PHOTOS``).

Deployed ``20897c9`` on 2026-12-29 at 21:25 to staging with ``just deploy-one python_podcast staging``, after a dump of the
database. In production since 2026-12-30.
Verified on staging: the ten feeds have the same 69 GUIDs and files as before. In the five themes at 390 and 1280 px in Chromium
and WebKit search and filter work, an episode plays and goes on after a link within the site, and the transcript opens. The
number of image sizes is the same as before, the static files are those of the packages, no errors in the journal,
``just smoke`` passes. No request failed while the site was deployed.
Rollback: deploy ``e6b042d`` with ``collectstatic --clear``; the empty table can stay.


2026-12-29 fixes of django-cast and the five themes, small covers (staging)
---------------------------------------------------------------------------

``e6b042d`` takes django-cast ``d170b084``, django-indieweb ``b50f2334``, cast-bootstrap5 ``ec183350``, cast-react ``d2495bf9``,
cast-svelte ``78306dd5``, cast-vue ``dfb4539b`` and cast-webcomponents ``a1d48e50``, and has the theme choice and the forms of
``ad569a2``. Migrations ``cast.0108`` (help texts), ``cast.0109`` (one empty column) and ``cast.0110`` (one empty table). The
conversion of videos, the upload of audio to Voxhelm and the upload page with one file field stay off.

Deployed ``e6b042d`` on 2026-12-29 at 20:07 to staging with ``just deploy-one python_podcast staging``, after a dump of the
database. In production since 2026-12-30.
Verified on staging: the ten feeds have the same 69 GUIDs and files as before; list, episode, transcript, page 2, search and
an episode with comments in all themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways
scrolling. In the five themes an episode plays, goes on after a link within the site, and chapters and transcript open; the
title in the bar leads to the episode (the bar of the Bootstrap 5 theme has no such link). Lighthouse on phones gives 100 for
performance, accessibility and best practices. The number of image sizes is the same as before, the static files are those of
the packages, no errors in the journal, ``just smoke`` passes. No request failed while the site was deployed.
Rollback: deploy ``9b96d80`` with ``collectstatic --clear``. The migrations can stay: the column and the table are empty.
Before turning on the conversion of videos or the upload to Voxhelm, read the way back in the release notes of django-cast.


2026-12-29 player bar stays in place (staging)
----------------------------------------------

``9b96d80`` opens chapters and transcript above the bar of the player instead of inside it and relocks django-cast from
``6546bb1e`` to ``e4180f3c``: long transcripts scroll smoothly in Safari, "Text folgen" waits while the reader scrolls, and the
buttons for the previous and next match are disabled without matches. No migration.

Deployed ``9b96d80`` on 2026-12-29 at 12:42 to staging. It was not deployed to production on its own.
Verified on staging with ``/show/python-315/`` in the Bootstrap 5 and pp themes at 390 and 1280 px in Chromium and WebKit: the
bar is 166 to 175 px high, and the play button and the slider stay on the same pixel when a panel opens (344 px higher
before). A scroll step in WebKit takes 0.2 ms (2.0 to 2.4 ms before). The transcript stays where the reader scrolled to.
Rollback: deploy ``2174768`` with ``collectstatic --clear``; no database step.


2026-12-29 players after a broken connection, pp theme on phones, readable code
-------------------------------------------------------------------------------

``2174768`` takes django-cast ``6546bb1e``, cast-bootstrap5 ``b5713dd0``, cast-react ``68872abf``, cast-vue ``6b7a0947`` and
cast-webcomponents ``9b8879d5``, and keeps episodes in the pp theme within a phone's screen (``63f9c0a``). No migration.

Deployed ``2174768`` on 2026-12-29 to staging (10:48) and then production (10:52) with ``just deploy-one python_podcast
<host>``, production after a fresh database backup (Echoport run 9662).
Verified on both hosts: the ten feeds have the same 69 GUIDs and files as before; list, episode, transcript, page 2, search
and an episode with comments in all themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways
scrolling, now also in the pp theme; an episode plays in every theme (206); "antworten" works after a link within the
site; every list has a page title; the static files are those of the packages; no errors in the journal; ``just smoke``
passes. No request failed while the site was deployed.
Rollback: deploy ``8346b47`` with ``collectstatic --clear``; no database step.


2026-12-29 players, comments after navigation and long words
------------------------------------------------------------

``8346b47`` takes django-cast ``66c36137``, django-indieweb ``66a579d4``, cast-bootstrap5 ``4b813727``, cast-vue ``b47e225b``, cast-react
``521d4ca5``, cast-svelte ``159f83b8`` and cast-webcomponents ``09bc058e``. It also has the comments, search and theme menu after navigation,
the show-note links, the German account pages and the error mails of staging (``e1ca7b2`` to ``9165b4e``). No migration.

Deployed ``8346b47`` on 2026-12-29 to staging (10:01) and then production (10:04) with ``just deploy-one python_podcast
<host>``, production after a fresh database backup (Echoport run 9647).
Verified on both hosts: the ten feeds have the same 69 GUIDs and files as before; list, episode, transcript, page 2, search
and an episode with comments in all themes at 390 and 1280 px in Chromium and WebKit, without script errors or sideways
scrolling (except the comments page in the pp theme at 390 px, as before); an episode plays in every theme (206); "antworten"
points to its comment after a link within the site; the static files are those of the packages; no errors in the journal;
``just smoke`` passes. No request failed while the site was deployed.
Rollback: deploy ``8676e1a`` with ``collectstatic --clear`` (see the entry below); no database step.


2026-12-29 gallery images at the post, fixes of django-cast and three themes
----------------------------------------------------------------------------

``8676e1a`` relocks django-cast from ``6efc7edb`` to ``50a9fcaf``, cast-svelte to ``3dd8c54a``, cast-webcomponents to
``7f66d6ae`` and cast-vue to ``5c811161``. Migration ``cast.0106`` adds ``Post.gallery_images`` and fills it from the old
gallery table (this site has no galleries), ``cast.0107`` adds one empty column.

Deployed ``8676e1a`` on 2026-12-29 at 08:39 to production with ``just deploy-one python_podcast production``, after
staging and a fresh database backup (Echoport run 9642).
Verified on both hosts: the same numbers of posts, images and renditions as before, the six feeds with 69 entries each and
16 pages in all themes are the same as before, web and worker active, no errors in the journal. ``just smoke`` passes on
production.
Rollback: with the new code run ``manage.py migrate cast 0105``, then deploy ``d4576cd``. Most pages answer 500 between the
two steps. ``collectstatic`` must run with ``--clear`` for that deploy: it keeps files that are newer than those of the
package, so the Vue theme would otherwise look for the scripts of the newer version and answer 500 (seen on staging).

2026-12-29 card pictures and dependencies
-----------------------------------------

Deployed ``d4576cd`` on 2026-12-29 to staging (07:25) and then production (07:27) with ``just deploy-one python_podcast
<host>``. The list of episodes stays up when the small picture of a play card cannot be made
(``docs/enhanced_navigation.rst``), and dependencies are updated. No migration.
Verified on both hosts: the list in all themes, the feed, the imprint and the privacy page have the same size as before, the
cards still show their small pictures, the new packages are installed, web and worker are active with ``NRestarts=0``, no
errors in the journal, and ``just smoke`` passes. The storage error was tested locally only.
Rollback: deploy ``c1eb8d8`` the same way; no database step.

2026-12-29 unused backup storage alias and styleguide settings
--------------------------------------------------------------

Deployed ``c1eb8d8`` on 2026-12-29 at 07:15 to production with ``just deploy-one python_podcast production``, after
staging. It relocks django-cast from ``4344b18b`` to ``6efc7edb``, which has no ``media_backup`` and ``media_restore``
commands and no remote media in the styleguide, and removes the storage alias ``backup``.
Verified on both hosts: the alias, the commands and the settings are gone, ``media_stale`` and ``media_replace`` are still
there, no open migration, ``just smoke`` passes, 20 pages and the feed have the same size as before, no errors in the journal.
Rollback: deploy ``0897730`` the same way; no database step.

2026-12-29 storage errors, cache of the Vite files, old documents, django-indieweb 849e57c
------------------------------------------------------------------------------------------

``0897730`` keeps the list of episodes up when the picture of its link preview cannot be made (``docs/seo.rst``), lets
browsers keep the files Vite names with a checksum, keeps documents with an old extension editable
(``docs/documents.rst``) and updates django-indieweb from ``7d5e999`` to ``849e57c``. No migration.

Deployed ``0897730`` on 2026-12-29 to staging (06:58) and then production (07:07) with ``just deploy-one python_podcast
<host>``. Staging also got the ``X-Robots-Tag: noindex`` header from ops-control. ``main`` already had later commits, among them
a newer django-cast; they are not part of this deploy.
Verified on both hosts: the list in all themes, the feed, the imprint and the privacy page answer 200 and load the same static
files as before; a Vite file has ``max-age=315360000, public, immutable`` and one without a checksum still 60 seconds. Web and worker
are active with ``NRestarts=0``, no errors in the journal, and ``just smoke production`` passes. On staging, a Webmention
from a page to itself gets 400. The storage error and the documents were tested locally only.
Rollback: deploy ``9568e86`` the same way; no database step.

2026-12-29 heights of pictures, viewer and fields of the four themes
--------------------------------------------------------------------

``9568e86`` pins cast-vue ``90e6238b``, cast-react ``b5e692ee``, cast-svelte ``d2b337a3``, cast-webcomponents ``39f02a06``,
cast-bootstrap5 ``83fa8d36`` and django-cast ``4344b18b``. Pictures have their real height in the HTML, so that the text no
longer moves when they load; the picture viewer fits the window; the filters work in Safari; light pictures on phones come
from the site itself. The imprint has a description, proper headings and a short link text. No migration.

Deployed ``9568e86`` on 2026-12-29 at 06:48 to production with ``just deploy-one python_podcast production``, after staging. With it the
home of the site got mode ``0750`` (``docs/FILE_ACCESS.md`` in ops-control).
Verified on production: pages, pictures, audio with ranges, static files and feeds; the four themes in WebKit, and in Firefox
on staging; ``just smoke`` passes, no errors in the journal, and the default view is the same as before, except that long
headings wrap on phones.
Lighthouse on phones, 85 posts of both sites on production: performance 100 on all of them with React and Svelte, on 84 with
Web Components and on 83 with Vue. The others have 98 or 99 because of one large picture at the top. Accessibility is 100
everywhere. Two posts with embedded foreign content have 92 and 96 for best practices.
Rollback: deploy ``82690ae`` the same way; no database step.

2026-12-29 late fonts in the Web Components theme
-------------------------------------------------

``82690ae`` updates cast-webcomponents from ``503d2773`` to ``606aabcc``: a font that arrives after the page is painted is used
from the next page on, so that it no longer moves the page. No migration.

Deployed ``82690ae`` on 2026-12-29 to staging and then production with ``just deploy-one python_podcast <host>``.
Verified on both hosts: on a slow phone in Chrome the list of episodes no longer shifts (0.12 before, now 0), ``just smoke``
passes, no errors in the journal, and the default view is the same as before.
Rollback: deploy ``c417272`` the same way; no database step.

2026-12-28 corrections to the four themes in the evening
--------------------------------------------------------

``c417272`` links imprint, privacy and the about page in the footers of the Vue, React and Svelte themes; the redesigns had
left no way there. It pins cast-vue ``20552d19``, cast-react ``44753e9d`` and cast-webcomponents ``503d2773``: lighter
pictures on phones, and in the React theme sound that goes on when a visitor opens one of these pages. No migration.

Deployed on 2026-12-28 to staging and then production with ``just deploy-one python_podcast <host>`` in steps:
``b56bc90``, ``cd92a1a``, ``e9863bd``, ``bc8ef56``, ``c417272``. The first one lacked ``66cb2c0``, which another session had
deployed shortly before, so production ran django-cast ``ae59a3fc`` again from 22:58 to 23:00; no task ran in that time.
Before a deploy, ``git fetch`` and compare with ``origin/main``.
Verified on both hosts: imprint and privacy are linked on every kind of page in the four themes (the default theme leads
there over the about page), sound goes on in WebKit, Firefox and Chrome, ``just smoke`` passes, no errors in the journal.
Lighthouse on production (median of three, phone and desktop): 100 on every kind of page except the imprint itself.
Rollback: deploy ``30d1593`` the same way; no database step.

2026-12-28 image sizes of drafts in the background, django-cast 9b453a27
------------------------------------------------------------------------

``66cb2c0`` updates django-cast from ``ae59a3fc`` to ``9b453a27``. Saving a draft queues the missing sizes of its
images for ``python-podcast-db-worker``. The preview opens at once with placeholders and shows each image when it is
ready; an image whose file cannot be read is marked. No migration.

Deployed ``66cb2c0`` on 2026-12-28 to staging and then production with ``just deploy-one python_podcast <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the timers are active, the new script is in
the static files, no errors in the journal and ``just smoke`` passes. The preview of drafts was tried with the same
django-cast on the staging site of homepage in all five themes, not on this site.
Rollback: deploy ``be66b1c`` the same way; no database step. Every way back from ``66cb2c0`` or later to a version
before ``66cb2c0`` also has to look at the queue, besides the steps in the newer entries above: the older worker does
not know the task ``cast.rendition_tasks.create_draft_renditions`` and marks each one still in the queue as failed. So
leave drafts and their previews alone for a moment, let the running worker finish, and deploy when this prints 0::

    cd /home/python-podcast/site && sudo -u python-podcast .venv/bin/python manage.py shell \
        --settings=config.settings.production -c "from django_tasks_db.models import DBTaskResult; \
        print(DBTaskResult.objects.filter(task_path='cast.rendition_tasks.create_draft_renditions', \
        status__in=['READY', 'RUNNING']).count())"

(``config.settings.staging`` on staging.) Leave the other tasks in the queue alone; transcripts and mails are among them.
If it cannot wait, deploy at once: the drafts are safe, the failed tasks stay in the list of results, and the older
version makes the missing sizes itself when somebody opens the preview.

2026-12-28 German wording of the Web Components theme
-----------------------------------------------------

``9423ce4`` updates cast-webcomponents from ``dc8cdcad`` to ``3d691d02``: its German texts have a context of their own and
no longer mix with those of other packages. The theme says "Folge" and "Mitwirkende" again. No migration.

Deployed ``9423ce4`` on 2026-12-28 to staging and then production with ``just deploy-one python_podcast <host>``.
Verified on both hosts: the labels of all themes, and the default view is the same as before; on staging, the theme in
WebKit and Firefox. Web and worker are active with ``NRestarts=0`` and ``just smoke`` passes.
Rollback: deploy ``99a55e0`` the same way; no database step.

2026-12-28 four themes: React and Vue redesigned, Svelte and Web Components new
-------------------------------------------------------------------------------

``99a55e0`` pins cast-vue ``4e18972e``, cast-react ``4a49d7c``, cast-svelte ``03fc5191`` and cast-webcomponents ``dc8cdcad``.
Svelte and Web Components are new in the theme menu. The default theme and the imprint stay the same. No migration.

Deployed on 2026-12-28 to staging and then production with ``just deploy-one python_podcast <host>``: first
``a9f6d36``, and minutes later ``99a55e0``. With the first one, the German texts of cast-webcomponents also replaced
"Hosts und Gäste" in the default theme; the theme now comes after ``cast`` in ``INSTALLED_APPS``.
Verified on staging and then on production in WebKit and Firefox (Playwright), phone and desktop: player, chapters,
transcript that follows the sound, search, theme menu, dark mode, gallery, and sound that goes on between pages.
Safari itself was not used. Screenshots of the default view before and after are the same. Web and worker are active with ``NRestarts=0``,
no errors in the journal, and ``just smoke`` passes.
Rollback: deploy ``a986fac`` the same way; no database step. Visitors who chose Svelte or Web Components then get
the default theme.

2026-12-28 menu entry "Newsletter", scheduled date of posts, django-cast ae59a3fc
---------------------------------------------------------------------------------

``a986fac`` updates django-cast from ``b23122dd`` to ``ae59a3fc``. The menu entry for the newsletter subscribers
is called "Newsletter" and is no longer cut off. A new episode that goes live on schedule shows the scheduled
date. Migration ``cast.0105`` adds the empty column ``Post.automatic_visible_date`` and changes no data.

Deployed ``a986fac`` on 2026-12-28 to staging and then production with ``just deploy-one
python_podcast <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the timers are active, ``cast.0105`` is
applied and ``just smoke`` passes; the feed and its newest entry answer 200. On staging, the menu entry is
readable in a browser in German and English, at desktop and phone width.
Rollback: deploy ``e828857`` the same way; the column can stay, no database step.

2026-12-27 no reported inline scripts
-------------------------------------

``17250f1`` moves the scripts of the show page, the episodes and the subscribe page to static files and
allows the early color mode script by its hash (``docs/csp.rst``). It updates cast-bootstrap5 from
``57bd1ec0`` to ``1348a878`` and django-cast from ``59a4c3e5`` to ``b23122dd``. No migration.

Deployed ``17250f1`` on 2026-12-27 to staging and then production with ``just deploy-one
python_podcast <host>``.
Verified on both hosts: ``just smoke`` passes. In a browser, 8 pages report no violation of the policy, also
while an episode plays. The episode keeps playing when the page changes to the list. The color mode is set
before the first frame and the switch keeps its value after a reload. Paging, search, the popup of the
subscribe button and copying a link work; the comment form is there, but no comment was sent.
Lighthouse 13.9.1 on production: Accessibility and Best Practices are 100 on the show page and on an
episode, mobile and desktop.
Rollback: deploy ``0a0e35f`` the same way; no database step.

2026-12-27 player on narrow phones, no link secrets in the log, sqlparse 0.6.1
------------------------------------------------------------------------------

``0a0e35f`` fits the bar of the player on phones from 320 pixels on, logs the URL pattern instead of the
path (`Logging`_) and updates sqlparse to 0.6.1 (CVE-2026-112307) and django-cast from ``00c5075d`` to
``59a4c3e5`` with readable keys in the keyboard shortcuts. No migration.

Deployed ``0a0e35f`` on 2026-12-27 to staging and then production with ``just deploy-one
python_podcast <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the timers are active and ``just
smoke`` passes. An episode plays, 84 public addresses answer as before, and a made-up newsletter link and an
unknown address left no path in the journal. The bar and the shortcuts were looked at in both themes, light
and dark, with a width of 320, 390 and 1280 pixels.
After a page of the newsletter, a process writes ``<html lang>`` as ``de-de`` instead of ``de-DE`` until it
restarts: django-cast renders these pages with ``translation.override``. This is not new, and both mean
the same.
Rollback: deploy ``a2bcffe`` the same way; no database step.

2026-12-24 player in German, django-cast 00c5075d
-------------------------------------------------

``d52f9df`` and ``a2bcffe`` update django-cast from ``fef9b2ee`` to ``00c5075d`` and show the texts of the
player, the episode card and the dock in German. No migration.

Deployed ``a2bcffe`` on 2026-12-24 to staging and then production with ``just deploy-one
python_podcast <host>``. No open database tasks before the production restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the four processes are warmed up,
scheduled publishing runs, the page cache serves the German texts and ``just smoke`` passes. 112 public
addresses in all themes answer as before, apart from the texts of the player and the names of its
scripts. Card, dock, transcript, chapters, shortcuts and sharing were looked at in a browser with a width of
320, 390 and 1280 pixels.
The first deploy to staging had ``422e9eb8``, which changed ``<html lang>`` from ``de-DE`` to ``de-de``; it never
reached production.
Rollback: deploy ``3fde385`` the same way; no database step.

2026-12-24 no dead feeds in the default cache, django-cast fef9b2ee
-------------------------------------------------------------------

``cd2d92d`` updates django-cast from ``8246f84a`` to ``fef9b2ee``: django-cast respects the switched-off
feed cache of this site and no longer writes every built feed to the default cache. The editor is
in German. Migration ``cast.0104`` changes labels only and runs no SQL.

Deployed ``cd2d92d`` on 2026-12-24 to staging and then production with ``just deploy-one
python_podcast <host>``. No open database tasks before the production restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the four processes are warmed up,
scheduled publishing runs, the pages for guests are the same from memory and past it, and ``just
smoke`` passes. 69 public pages answer as before, apart from the file name of the player, and all ten
feeds with all their headers, compressed and as ``304``. Requests for the feeds left no new file in the
cache directory. On staging, the forms of a show and an episode and the windows to choose audio, video
and transcripts open in the editor.
On production, 1,574 files with 113 MB of old feeds are still there. Django removes some when the
cache reaches 10,000 entries; it holds 1,664.
Rollback: deploy ``5312031`` the same way; no database step.

2026-12-23 one loaded site for four processes
---------------------------------------------

The four web processes are now forked from one that has loaded the site (`Server Processes`_). The
change is in ops-deploy and ops-control; ``3161322`` only describes it.

Deployed ``3161322`` with ops-deploy ``d38e0420`` on 2026-12-23 to staging and then production
with ``just deploy-one python-podcast <host>``. No open database tasks before the production restart.
Verified on both hosts: the parent has no connection open, every worker its own to PostgreSQL, web and
worker are active with ``NRestarts=0``, scheduled publishing runs and ``just smoke`` passes. 68 public addresses on
production answer as before. On staging, the checks of the guest pages pass and a restart
answered every request: the longest wait was 5.3 s, where the site used to answer 502 for
2.8 s.
Memory of the site on staging: 559 MB before and 262 to 275 MB now after a start, 697 and
493 to 515 MB after 128 requests for eight kinds of pages. Response times are unchanged.
Rollback: ``app.preload`` empty in ops-control (its
``docs/HOMEPAGE_PYTHON_PODCAST_ECHOPORT.md``, "Preloading"), then deploy; no database step.

2026-12-23 images and transcripts in the background, django-cast 8246f84a
-------------------------------------------------------------------------

``c80b61c`` updates django-cast from ``0c4eb56c`` to ``8246f84a``: ``python-podcast-db-worker``
creates the image sizes of a published episode, no longer the request, and looks at a
running transcription every 30 seconds instead of waiting for it. It also brings the
timeouts for S3 and Mailgun (`Timeouts of S3 and Mailgun`_). No migration.

Deployed ``c80b61c`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal holds
no error since the start, and 26 public addresses (start page, lists, filter, search,
episodes, all feeds, login page) answer as before. On staging, publishing an episode with
ten photos of 12 megapixels in the editor took 0.5 s and held no transaction longer
than 0.3 s; all sizes were there after 64 s. A transcript of a one-minute audio came back
from Voxhelm with the second look.
Rollback: deploy ``2fd23a4`` the same way; no database step. The old version does not take
up a transcription that is running at that moment: start it again in the editor once it
counts as interrupted.

2026-12-23 pages for guests from memory
---------------------------------------

``2fd23a4`` gives visitors without a login finished pages and feeds from the memory of the
web processes (:doc:`guest_pages`). ``migrate`` creates triggers on the content tables; there
is no migration.

Deployed ``2fd23a4`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal holds
no error since the start and ``just smoke`` passes. On production,
87 public addresses are the same from the cache and past it, except for tokens.
On staging, changed titles, a draft, its preview, a moderated comment, a protected and an
unpublished post and lost database connections showed at once in all four processes.
In three browsers, comments, paging and the choice of a theme worked on pages from the cache.
Measured locally with production settings and four processes: a list took 0.8 instead of 28 ms
of computing time and the site answered 2,570 instead of 126 requests per second.
Rollback: ``DJANGO_GUESTCACHE=False`` (:doc:`guest_pages`, "Switch it off"). ``b7293b7`` is the last version
without the cache; it runs with the triggers.

2026-12-23 leaner pages and feeds, django-cast 0c4eb56c
-------------------------------------------------------

``eca1ff9`` updates django-cast from ``85a6b035`` to ``0c4eb56c``: lists, episodes and
feeds need fewer queries, and the player cards on overviews load all covers with one
query. No migration.

Deployed ``eca1ff9`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the lock file names ``0c4eb56c``, web and worker are active with
``NRestarts=0`` and the journal holds no error since the start. All 60 public addresses
(start page, lists, filters, search, all themes, 25 episodes, transcripts, all feeds,
login page) are unchanged except for tokens, 39 of them with player cards. On staging,
the preview, the editor and a visitor's comment worked.
Rollback: deploy ``4a417e9`` the same way; no database step.

2026-12-23 prepared database queries, no request transactions
-------------------------------------------------------------

``2c9166f`` prepares database queries and turns ``ATOMIC_REQUESTS`` off (`Database
Connections`_). No migration.

Deployed ``9966fbf`` (the same code) on 2026-12-23 to staging and then production with
``just deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal
holds no error since the start and ``just smoke`` passes. Seventeen public pages, all
feeds, the search, a filter and the login page are unchanged except for tokens. On
staging, admin pages, saving a draft and a visitor's comment worked. The site still
holds five PostgreSQL connections with 2 to 7 MB of memory each.
Measured on staging, before and after in turns in one process: an episode 59 and 52 ms,
the episode list 103 and 93 ms, a filter 71 and 62 ms, a search 117 and 101 ms. With
``ATOMIC_REQUESTS``, one 404 dropped all 34 prepared statements of a connection. The
index that Wagtail's search lacks on PostgreSQL would not be used here, the site has too
few pages.
Rollback: deploy ``afd7326`` the same way; no database step.

2026-12-23 addresses with umlauts, django-cast 85a6b035
-------------------------------------------------------

``afd7326`` updates django-cast from ``2114a898`` to ``85a6b035``: an
episode or show may have umlauts in its address.
Migration ``cast.0103`` adds the empty column ``Episode.external_guid``.

Deployed ``afd7326`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production restart.
Verified on both hosts: the venv names ``85a6b035``, web and worker are active with
``NRestarts=0``, the journal holds no warning since the start and ``just smoke``
passes. On staging, an episode with an umlaut (removed again) answered 200
over HTTPS, as did its transcript, its Twitter player and all ten feeds with it;
before the deploy its page and all feeds were server errors.
The episode list, all feeds and four episodes with transcript and Twitter player have
the same content as before on both hosts, apart from form tokens.
Rollback: deploy ``2f57ac2`` the same way; no database step, the previous version runs
with the new column.

2026-12-23 home pages with images, django-cast 2114a898
-------------------------------------------------------

``34db8be`` updates django-cast from ``0f93fcb2`` to ``2114a898``: a ``cast.HomePage``
no longer answers with a server error, with or without images. No migration. This site
has no such page yet.

Deployed ``34db8be`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``2114a898``, web and worker are active with
``NRestarts=0``, the journal holds no warning since the start and ``just smoke``
passes. On staging, three home pages (text, image, gallery) created in a transaction
that was rolled back answered 500 before and 200 after the deploy. On production, the
episode list and five episodes are unchanged except for the CSRF token and the time
stamp and hash of the comment form.
Rollback: deploy ``973e10a`` the same way; no database step.

2026-12-23 faster transcript pages, django-cast 0f93fcb2
--------------------------------------------------------

``e1297b1`` updates django-cast from ``f575221d`` to ``0f93fcb2``. Transcript pages and
transcript files read only the file they show from the media bucket. No migration.

Deployed ``e1297b1`` on 2026-12-23 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the journal
holds no error since the start and ``just smoke`` passes. On staging, a transcript page
makes 2 instead of 13 S3 requests. On production, the median time to the first byte of
four pages with three requests each fell from 0.68 s to 0.25 s, that of three
transcript files from 0.60 s to 0.18 s. The four pages and three files are unchanged
except for the CSRF token.
Rollback: deploy ``1952443`` the same way; no database step.

2026-12-22 transparent podcast cover, django-cast f575221d
----------------------------------------------------------

``bec119c`` updates django-cast from ``47a0b010`` to ``f575221d``. The podcast feeds
offer the transparent original of the cover as ``podcast:image``. Migration
``cast.0101`` adds the column ``feed_transparent_image``, ``cast.0102`` stores the copy
in the media bucket.

Deployed ``bec119c`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: both migrations are applied, web and worker are active with
``NRestarts=0``, the journal holds no error since the start and ``just smoke`` passes.
After the feed cache expired, the MP3 and M4A feeds, RSS and Atom, each had one
``podcast:image``; ``itunes:image`` and ``<image><url>`` were unchanged. The WebP on
the CDN is byte-identical to the original and has transparent pixels, the JPEG is the
same file as before. Staging passed the same checks after the nightly copy of the
production database.
Both hosts use one bucket: staging stored its copy first, so production's file name
ends in ``_NpBdgyJ``, and the nightly copy points staging to it as well. The first file
stays unused in the bucket.
Rollback: deploy ``d3e1357`` the same way; no database step. That version cannot create
iTunes artwork on the new schema. If it replaced the image of existing artwork, save
that artwork once more after upgrading again.

2026-12-22 error mails without personal data
--------------------------------------------

``f1eab08`` replaces Django's handler for the error mails to the admins
(:ref:`error-mails`). The recipients stay the same. No migration.

Deployed ``f1eab08`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the ``django`` logger has only the new handler, web and
worker are active with ``NRestarts=0``, the journal holds no error since the start,
``just smoke`` passes and the newsletter is off. On staging, a sample error with
addresses, cookies, credentials and form data in a shell with the in-memory mail
backend gave a mail with none of them; nothing was sent. On production, no error was
provoked.
Rollback: deploy ``219235a`` the same way; no database step.

2026-12-22 django-cast 47a0b010
-------------------------------

``219235a`` updates django-cast from ``1ac189dc`` to ``47a0b010``. Quotes and
lists sent to the editor API as Markdown keep their form; ``> Text`` was stored as
an empty quote and an ordinary paragraph. No migration.

Deployed ``219235a`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``47a0b010``, web and worker are active with
``NRestarts=0``, the journal holds no error since the start, ``just smoke`` passes
and the newsletter is off. In a shell on both hosts, Markdown with quotes and lists
kept its form through the API's conversion and back. On staging, a post and an episode created from
Markdown through the API and sent back with ``PATCH`` stayed the same, in a
transaction that was rolled back.
Rollback: deploy ``f746c47`` the same way; no database step.

2026-12-22 django-cast 1ac189dc
-------------------------------

``3bddae5`` updates django-cast from ``72097853`` to ``1ac189dc``. The
editor API no longer removes pictures, iframes, tables, code, anchors or the quote
around a paragraph when a client sends back a post it read; it shows such a
paragraph as a placeholder that keeps it unchanged. No migration.

Deployed ``3bddae5`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``1ac189dc``, web and worker are active with
``NRestarts=0``, the journal holds no error since the start, ``just smoke`` passes
and the newsletter is off. In a read-only transaction, the text blocks of all
episodes were converted to the API form and back without a loss; 20 of 189 are
placeholders, 15 of them empty paragraphs. On staging, a ``PATCH`` of each of the
18 episodes with such text kept it, in a transaction that was rolled back.
Rollback: deploy ``0b00cef`` the same way; no database step.

2026-12-22 django-cast 72097853
-------------------------------

``cefc06c`` updates django-cast from ``7efb967b`` to ``72097853``: the newsletter
can mail the whole post, stores the wording shown at signup and confirmation, and
asks for a voluntary reason after the confirmation (:doc:`newsletter`). The
newsletter stays off. Migration ``cast.0100`` adds columns with database defaults.

Deployed ``cefc06c`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``72097853``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. ``cast.0100`` is applied, the newsletter is off with the content
"teaser", there are no subscribers and the signup page answers 404.
Rollback: deploy ``16cde28`` the same way; no database step, the new columns can
stay.

2026-12-22 django-cast 7efb967b
-------------------------------

``16cde28`` updates django-cast from ``4c74bafa`` to ``7efb967b``: after a
contributor is renamed, transcripts of old episodes show the new name instead of
none. No migration.

Deployed ``16cde28`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``7efb967b``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes.
``manage.py assign_transcript_speakers`` ran once on each host after a dry run
with the same counts: 69 transcripts, 205 names assigned, none ambiguous, kept,
unmatched or failed. A second dry run found all 205 assigned, and the public
transcript output is unchanged. On staging, renaming every contributor in a
transaction that was rolled back kept all names, under the new name; before the
update every one of the 69 episodes lost names. The assigned rows can stay
after a rollback.
Rollback: deploy ``6f929e2`` the same way; no database step.

2026-12-22 django-cast 4c74bafa
-------------------------------

``8bb430b`` updates django-cast from ``b8768ec5`` to ``4c74bafa``: when the file of
an audio is replaced, approved voice samples that are a time range of it go back
to pending and need a new approval before they are used for speaker recognition
again. No migration.

Deployed ``8bb430b`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``4c74bafa``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, changing the
file of an audio set an approved sample to pending; changing the title did not.
On staging the contributor page carries the new check. The 40 approved voice samples on
production are unchanged.
Rollback: deploy ``7f72b07`` the same way; no database step.

2026-12-22 django-cast b8768ec5
-------------------------------

``7f72b07`` updates django-cast from ``c5bda186`` to ``b8768ec5``: the audio, video
and transcript choosers open for users who may choose but not add media. They
failed with a server error. No migration.

Deployed ``7f72b07`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``b8768ec5``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. On staging, in a transaction that was rolled back, a user with
only the choose permission got each chooser without the upload tab and could pick
an item, and the
upload was still refused.
Rollback: deploy ``3b6e1c2`` the same way; no database step.

2026-12-22 django-cast c5bda186
-------------------------------

``bae7aec`` relocks django-cast from ``2d6cd96f`` to ``c5bda186``: a withdrawn
speaker name leaves the published transcript, and deleting a user account keeps
its audio and video. Migration ``cast.0099`` drops ``NOT NULL`` from the user of audio and video and changes no
rows.

Deployed ``bae7aec`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``, after a production database backup. No open database
tasks before the production restart.
Verified on both hosts: the venv names ``c5bda186``, ``cast.0099`` is applied,
web and worker are active with ``NRestarts=0``, the journal holds no error and
``just smoke`` passes. On staging, in a transaction that was rolled back, a
withdrawn name left the transcript files, and audio, video and transcript of a
deleted account stayed. On production
the transcript files, a sample of the public transcripts and the feed items are
the same as before.
Rollback: deploy ``91b7e63`` the same way and leave the migration in place; the old
code runs with it. Give audio and video without a user one again first, since
the old admin fails on them (none on 2026-12-22).

2026-12-22 django-indieweb 7d5e999
----------------------------------

``cd3a3a6`` relocks django-indieweb from ``d5f9ddc`` to ``7d5e999``: spam set in
the admin survives a repeated submission, and pages that name their encoding
only in the HTML keep their umlauts. No migration.

Deployed ``cd3a3a6`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``7d5e999``, web and worker are active
with ``NRestarts=0``, the journal holds no error and ``just smoke`` passes. The
number of mentions per status, the MP3 feed, the discovery header and the
endpoint answers are the same as before; Micropub stays 404. On staging a
simulated mention kept its umlauts and stayed spam when received again, without
network access and in a transaction that was rolled back.
Rollback: deploy ``50c1c29`` the same way; no database step.

2026-12-22 Back to the episode list, django-cast 2d6cd96f, cast-bootstrap5 57bd1ec
----------------------------------------------------------------------------------

``8135711`` shows a later page of the episode list again on Back from an episode
and keeps the audio playing (:doc:`enhanced_navigation`). ``44cac8a`` updates
django-cast from ``3134014e`` to ``2d6cd96f`` and cast-bootstrap5 from
``69e65dd`` to ``57bd1ec``. No migration.

Deployed ``44cac8a`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. No open database tasks before the production
restart.
Verified on both hosts: the venv names ``2d6cd96f``, web and worker are active
with ``NRestarts=0`` and ``just smoke`` passes. In Chromium page 2, starting an
episode, opening one and Back shows page 2 with the audio still playing (``pp``
on both hosts, ``bootstrap5`` on staging). On staging a comment preview with a
signature more than two hours old worked, an old tab opened page 2 in cast-react
after a theme switch, and Back after switching from cast-react showed the list.
Known rest: the paging request of an old tab after a switch to cast-vue still
answers HTTP 500. The fix is in cast-vue ``f7a69d1``, not in the pinned
``v0.0.30``.
Rollback: deploy ``d853c1d`` the same way; no database step.

2026-12-22 django-cast 3134014e
-------------------------------

``c02b5bd`` updates django-cast from ``a01faab0`` to ``3134014e``: feeds keep
words and code lines apart, the rest is a restructuring without visible changes.
No migration.

Deployed ``c02b5bd`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. Staging had been on a state before
``59d5a68`` again, deployed from an older checkout; it now has that change too.
Verified on both hosts: the venv names ``3134014e``, web and worker are active
with ``NRestarts=0``, the journal holds no error since the start and ``just
smoke`` passes. Transcripts (WebVTT, Podcast Index, Podlove, HTML), episode
pages and modal facets are unchanged; the feeds differ only in the restored line
breaks. A comment preview works on staging with and without JavaScript.
Rollback: deploy ``916b169`` the same way; no database step.

2026-12-22 Back after a jump link and pp filter form
----------------------------------------------------

``59d5a68`` loads the right page when going back to a jump link and keeps the
dates and ordering in the ``pp`` filter form. No dependency change, no
migration.

Deployed ``59d5a68`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``.
Verified on both hosts: web and worker are active with ``NRestarts=0``, the
journal holds no warning and ``just smoke`` passes. In Chromium and WebKit,
with both themes, Back after a jump link shows the episode list again while
the started episode keeps playing.
Rollback: deploy ``56b91d8`` the same way; no database step.

2026-12-22 django-cast a01faab0
-------------------------------

``ee554e5`` updates django-cast from ``744f42cc`` to ``a01faab0``. No migration.

Deployed ``ee554e5`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``.
Verified on both hosts: the lock and the installed package name the commit, web
and worker are active with ``NRestarts=0``, the journal holds no warning and
``just smoke`` passes. The installed feed writer leaves out control characters;
no stored post or chapter title contains one.
Rollback: deploy ``360d428`` the same way; no database step.

2026-12-22 cast-bootstrap5 69e65dd and django-cast 744f42cc
-----------------------------------------------------------

``ede2438`` relocks cast-bootstrap5 from ``3f19527`` to ``69e65dd`` and
django-cast from ``813306ec`` to ``744f42cc``. No migration.
cast-vue and cast-react stay at ``v0.0.30`` and ``v0.0.13``: their ``main``
also contains the new looks, which are not released to the sites yet.

Deployed ``ede2438`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``.
Verified on both hosts: the lock names both commits, web and worker are active
with ``NRestarts=0``, the journal holds no warning and ``just smoke`` passes.
A search without results keeps the chosen tag in the filter form.
Rollback: deploy ``9c1172f`` the same way; no database step.

2026-12-22 django-indieweb d5f9ddc
----------------------------------

``9c1172f`` relocks django-indieweb from ``47a983a`` to ``d5f9ddc``. The
migration ``indieweb.0034`` widens ``Auth.state`` to 1024 characters.

Deployed ``9c1172f`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``, after the nightly database backup of the
same day. No open database tasks before the production restart.
Verified on both hosts: the venv names ``d5f9ddc``, ``indieweb.0034`` is
applied, web and worker are active with ``NRestarts=0``, the journal holds no
warning and ``just smoke`` passes. The number of counted Webmentions is the
same as before. On staging a mention stored with a lowercase escape, a
fragment and no trailing slash was found under the page address, in a
transaction that was rolled back.
Rollback: deploy ``6746ad5`` the same way; no database step.

2026-12-22 Replaced images and item authors
-------------------------------------------

``6746ad5`` relocks django-cast to ``813306ec``, sets
``CAST_RENDITION_TASK_BACKEND`` to the existing database worker, so a replaced
image gets its sizes by itself, and removes the outdated item author finding
from ``podcast_feed_check``. No migration and no ``.env`` change.

Deployed ``6746ad5`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. Both hosts ran django-cast ``b8170ee0``
before. No open database tasks before the restarts. Verified on both hosts:
web and worker are active with ``NRestarts=0``, the journal holds no warning,
the new task and setting load and ``just smoke`` passes. On staging the worker
ran the task for an image that does not exist. No image was replaced on either
host. On production the feed names the podcast's author in every item, and
``podcast_feed_check`` reports only the WebP artwork.
Rollback: deploy ``bdd1c54`` the same way; no database step.

2026-12-22 Shownote publishing and email links
----------------------------------------------

``1cca90a`` keeps ``convert_show_notes --publish`` from making episodes public
that are not live and from publishing unreviewed ``detail`` edits
(``docs/convert-show-notes-runbook.rst``). ``1810e09`` sets
``WAGTAILADMIN_BASE_URL`` to the address of the site, per settings module; the
admin path moved to ``CMS_URL`` and stays ``/cms/``. No migration, dependency
or ``.env`` change.

Deployed ``1810e09`` on 2026-12-22 to staging and then production with ``just
deploy-one python_podcast <host>``. Both hosts ran ``ca7ff68`` before; its
``uv.lock`` is unchanged. No open database tasks before the restarts. Verified
on both hosts: the deployed command and ``config/urls.py`` have the sha256 of
the worktree, a rendered notification footer links to ``/cms/account/`` of the
same site, web and worker are active with ``NRestarts=0``, the journal holds no
warning, ``just smoke`` passes and ``/cms/login/`` answers 200. No email was
sent and the conversion command was not run on either host.
Rollback: deploy ``ca7ff68`` the same way; no database step.

2026-12-11 Shownote list semantics
----------------------------------

``69fcafa`` keeps shownote list items with HTML attributes (for example a
fragment target) and numbered sub-lists as original HTML during
``convert_show_notes``; eligible neighbouring items still convert, and the
warning names the section. No migration, settings or ``.env`` change. Local
gates: pre-commit hooks on the changed files,
``python_podcast/pp/tests/test_show_note_converter.py`` and
``test_convert_show_notes_command.py`` on a local PostgreSQL (230 passed).

Deployed ``69fcafa`` on 2026-12-11 to staging and then production with ``just
deploy-one python_podcast <host>`` from ops-control ``cdb464d8``, with
``PROJECTS_ROOT`` at a clean worktree of ``69fcafa``. Production already ran
the django-cast relock ``3a59ca70`` (``3abf3ab``); staging was still on
``421ce264`` and received it with this deploy (``cast.0098``, help text
only). Both ``pyinfra-check`` plans changed only the source sync and the steps
it triggers. No open database tasks before either restart. Verified on both
hosts: the deployed ``converter.py`` has the sha256 of the worktree, web and
worker are active with ``NRestarts=0``, the journal holds no warning since the
deploy and ``/show/`` answers 200. A converter probe on each host (heading,
plain item, item with ``id``, numbered sub-list) kept the ``id`` once and both
numbered steps in one HTML paragraph, with two warnings naming the section.

2026-12-11 Enclosure size verification
--------------------------------------

``bc2b608`` and ``a0d3d79`` add ``podcast_feed_check
--verify-enclosure-sizes`` (see above). Only the manual command and its docs
change: no migration, lockfile, settings or ``.env`` change. Local gates:
pre-commit hooks on the changed files and ``tests/test_podcast_feed_check.py``
on a local PostgreSQL (48 passed; the one failure,
``test_default_repository_renders_every_item_author_empty``, fails the same way
on the unchanged ``main``).

Deployed ``a0d3d79`` over ``fe31689`` on 2026-12-11 to staging and then
production with ``just deploy-one python_podcast <host>`` from ops-control
``b65bc7b2``, with ``PROJECTS_ROOT`` at a clean worktree of ``a0d3d79``. Both
``pyinfra-check`` plans changed only the source sync and the steps it
triggers; an ``rsync --checksum`` dry run against each host listed only the
four changed files. Verified on both hosts: the deployed
``podcast_feed_check.py`` has the sha256 of the worktree, web and worker are
active with ``NRestarts=0``, the journal holds no warning since the deploy and
``/show/`` answers 200. ``podcast_feed_check --verify-enclosure-sizes``
checked 68 feed episodes on each host and reported no size finding, only the
two known problems (the WebP iTunes artwork and the empty item authors). The
post-deploy software inventory refresh was skipped because the deploy
``PROJECTS_ROOT`` held no ops-deploy clone.

Rollback: deploy ``fe31689`` the same way; no database step.

2026-12-10 Deep artwork check
-----------------------------

``769e6bd`` to ``72b2b71`` add ``podcast_feed_check --deep-artwork`` (see
above). Only the manual command and its docs change: no migration, lockfile,
settings or ``.env`` change. Local gates: pre-commit hooks on the changed files
and ``tests/test_podcast_feed_check.py`` on SQLite (38 passed; the one failure,
``test_default_repository_renders_every_item_author_empty``, fails the same way
on the unchanged ``main``).

Deployed ``72b2b71`` over ``7e57ff7`` on 2026-12-10 to staging and then
production with ``just deploy-one python_podcast <host>`` from ops-control
``e853c1e6``, with ``PROJECTS_ROOT`` at a clean worktree of ``72b2b71``. Both
``pyinfra-check`` plans changed only the source sync and the steps it
triggers; an ``rsync --checksum`` dry run against each host listed only the
four changed files. Verified on both hosts: the deployed
``podcast_feed_check.py`` has the sha256 of the worktree, web and worker are
active with ``NRestarts=0``, the journal holds no warning since the deploy and
``/show/`` answers 200. ``podcast_feed_check`` with and without
``--deep-artwork`` reports the same two known problems (the WebP iTunes
artwork and the empty item authors), so the deep decode itself did not run
against the live cover.

Rollback: deploy ``7e57ff7`` the same way; no database step.

2026-12-10 Unambiguous feed check and staged shownote archive runs
------------------------------------------------------------------

``c19eecd`` to ``5cc9106`` add ``podcast_feed_check --podcast-id ID`` and stop
an ambiguous ``--podcast SLUG`` before any media probe or duration repair.
``adc1cc3`` to ``0d9b8ca`` add ``convert_show_notes --limit``, ``--after-id``
and ``--through-id`` for staged archive runs (see
``docs/convert-show-notes-runbook.rst``). Only the manual commands and their
docs change: no migration, lockfile, settings or ``.env`` change. Local gates
on PostgreSQL 17: prek on the changed files, Sphinx ``-W``,
``python_podcast/pp/tests/test_convert_show_notes_command.py`` (106 passed) and
``tests/test_podcast_feed_check.py`` (25 passed; the one failure,
``test_default_repository_renders_every_item_author_empty``, fails the same way
without this change because the locked django-cast ``develop`` now renders item
authors).

Deployed ``0d9b8ca`` over ``c112165`` on 2026-12-10 to staging and production
with ``just deploy-one python_podcast <host>`` from ops-control ``450cc782``,
with ``PROJECTS_ROOT`` at the parent of a ``git archive`` export of
``0d9b8ca``. Both ``pyinfra-check`` plans changed only the source sync and the
steps it triggers. No task result was ``READY`` or ``RUNNING`` before
deploy-one, and none afterwards on production. Verified on both hosts: the
deployed ``podcast_feed_check.py`` and ``convert_show_notes.py`` have the
sha256 of the export, web and worker are active with ``NRestarts=0``,
``podcast_feed_check --podcast-id 999999999`` ends with ``No public live
podcast with page ID 999999999.`` and ``convert_show_notes --limit 0`` with
``--limit must be positive.``; the journal holds no warning since the deploy
and ``/show/`` and the MP3 feed answer 200.

Rollback: deploy ``c112165`` the same way; no database step.

2026-12-10 Shownote conversion by page ID
-----------------------------------------

``f71edee`` to ``58c761c`` (merge ``c112165``) add the repeatable
``convert_show_notes --episode-id`` selector next to ``--slug`` (see
``docs/convert-show-notes-runbook.rst``). Only the manual command and its
docs change: no migration, lockfile, settings or ``.env`` change. Local gates
on PostgreSQL 17: prek on the changed files, Sphinx ``-W`` and
``python_podcast/pp/tests/test_convert_show_notes_command.py`` (96 passed).

Deployed ``c112165`` over ``2d9cf85`` on 2026-12-10 to staging (12:30
UTC) and production (12:31 UTC) with ``just deploy-one python_podcast
<host>`` from ops-control ``3b0ede08``, with ``PROJECTS_ROOT`` at the parent of
a ``git archive`` export of ``c112165``. Both ``pyinfra-check`` plans changed
only the source sync and the steps it triggers. No task result was ``READY``
or ``RUNNING`` before deploy-one. Verified on both hosts: the deployed
``convert_show_notes.py`` has the sha256 of the export, web and worker are
active with ``NRestarts=0``, ``convert_show_notes --help`` lists
``--episode-id`` and a read-only call with an unknown ID ends with
``Unknown episode ID(s)``; production had no warning in the journal and
``/show/`` and the MP3 feed answered 200.

Rollback: deploy ``2d9cf85`` the same way; no database step.

2026-12-10 Security relock, cache size, log viewer
--------------------------------------------------

``2b1facd`` to ``b82080d`` (merge ``2d9cf85``) relock django-allauth 65.19.5
to 65.23.1, psycopg/psycopg-binary 3.3.6 to 3.3.10 and, in its own commit
``b4db4a7``, gunicorn 26.2.0 to 27.0.1 (nothing else in ``uv.lock``; allauth's
account and socialaccount migrations are unchanged); give the production
``default`` file cache ``MAX_ENTRIES`` 10,000 and ``TIMEOUT`` 600 and Wagtail
renditions their own ``renditions`` cache in ``<DJANGO_CACHE_LOCATION>/renditions``;
switch Sentry profiling to ``profiles_sample_rate``; and, without effect on
the hosts, replace the log viewer, remove ``just deploy-bootstrap``,
``scripts/prod_backup.py`` and dead settings. No migration, no ``.env``
change. Before the deploy the production cache directory held 263 files
against the old limit of 300. Local gates: prek on the range, ``uv lock
--check``, Sphinx ``-W``, ``gunicorn --check-config`` with the launcher's
arguments, and on PostgreSQL 17 the Webmention tests with migrations (62
passed) and the suite without e2e (1079 passed, 1 skipped, 1 failed:
``tests/test_podcast_feed_check.py::test_default_repository_renders_every_item_author_empty``
fails the same way on ``045c9e1``, since the django-cast relock ``aa64bac``
renders the item authors that the check still reports as empty).

Deployed ``2d9cf85`` over ``045c9e1`` on 2026-12-10 to staging (12:05 UTC)
and production (12:07 UTC) with ``just deploy-one python_podcast <host>``
from ops-control ``3b0ede08``, with ``PROJECTS_ROOT`` at the parent of a
clean worktree of ``2d9cf85``, each under the shared deploy lock of the host.
Both ``pyinfra-check`` plans changed only the source sync and the steps it
triggers; no route, unit, launcher or ``.env`` change. No task result was
``READY`` or ``RUNNING`` before or after deploy-one. Verified on both hosts:
the venv has gunicorn 27.0.1, allauth 65.23.1 and psycopg 3.3.10; web and
worker run with new PIDs and ``NRestarts=0`` and no warning in the journal
since the restart; ``/accounts/login/``, ``/show/``, the MP3 feed and
``/sitemap.xml`` answered 200 (production also through
``https://python-podcast.de``); new renditions land in the ``renditions``
subdirectory (cold after the deploy, as expected).

Rollback: deploy ``045c9e1`` the same way, under the host's deploy lock and
with the task result check before and after deploy-one; no database step.
The ``renditions`` subdirectory can stay.

2026-12-10 Link preview of the show list
----------------------------------------

``0c07c87`` to ``8ea1606`` (merge ``5a5099b``) give the episode list an
og/twitter website card and, on a podcast's own address, ``PodcastSeries``
JSON-LD, the ``bootstrap5`` subscribe page a canonical link and the about
page a description (see ``docs/seo.rst`` "Link previews"). No migration,
lockfile, settings or ``.env`` change of its own. Local gates on PostgreSQL
17: prek on the range; ``tests/test_pp_page_metadata.py``,
``tests/test_canonical_and_sitemap.py``, ``tests/test_cast_react_theme.py``,
``tests/test_csp.py``, ``tests/test_feed_config.py``,
``tests/test_player_card_queries.py`` and ``tests/test_navigation_runtime.py``
(204 passed) on the merged lock.

Deployed ``5a5099b`` on 2026-12-10 to staging (10:45 UTC, over ``da9961d``)
and production (10:47 UTC, over the django-cast relock ``aa64bac``, which was
already live there) with ``just deploy-one python_podcast <host>`` from
ops-control ``27766cf4``, with ``PROJECTS_ROOT`` at the parent of a clean
worktree of ``5a5099b``, each under the shared deploy lock of the host. On
staging the deploy also brought ``aa64bac`` (django-cast ``421ce264``) and
applied its migrations ``cast.0096`` and ``cast.0097``; production had them
already. Both ``pyinfra-check`` plans changed only the source sync and the
steps it triggers; no route, unit or ``.env`` change. No task result was
``READY`` or ``RUNNING`` before or after deploy-one; web and worker run with
new PIDs and ``NRestarts=0``, no warning from the new processes. Verified on
staging (through the tailnet) and production: ``/show/`` has the website card
with ``og:image`` as the JPEG rendition
``….fill-1200x630.format-jpeg.jpegquality-75.jpg`` (200, ``image/jpeg``) and
exactly one JSON-LD block with the MP3 feed as ``webFeed``; ``/show/?page=2``
has the card with its own URL and no JSON-LD; ``/show/feed/`` has exactly one
canonical link (``https://python-podcast.de/show/feed/``); ``/about/`` has its
description. An episode, the MP3 feed and ``/sitemap.xml`` answered 200.

Rollback: deploy ``aa64bac`` the same way (not ``da9961d``: that would undo
the django-cast relock on production), under the host's deploy lock and with
the task result check before and after deploy-one; no database step.

2026-12-10 Wagtail 8.1.1 and allauth settings
---------------------------------------------

``381d58c`` and ``e057fd6`` (merge ``da9961d``) move ``uv.lock`` from Wagtail
8.1 to 8.1.1 (security release of 2026-12-07; nothing else in the lock
changed; the 8.1.1 wheel ships the same migration files as 8.1) and replace
``ACCOUNT_AUTHENTICATION_METHOD``/``ACCOUNT_EMAIL_REQUIRED`` with
``ACCOUNT_LOGIN_METHODS``/``ACCOUNT_SIGNUP_FIELDS`` (same login and signup
rules). No migration, no ``.env`` change. Local gates on PostgreSQL 17: prek
on the changed files, ``uv lock --check``, the Webmention tests with
migrations (62 passed) and the suite without e2e (1052 passed, 1 skipped, 4
failed in ``tests/test_dev_recipes.py``, which passed in a rerun with the
venv first in ``PATH``: its recipes call ``python3``, and the macOS
``/usr/bin/python3`` 3.9 does not catch socket timeouts as ``TimeoutError``).

Deployed ``da9961d`` over ``5968fb6`` on 2026-12-10 to staging (10:24 UTC)
and production (10:26 UTC) with ``just deploy-one python_podcast <host>``
from ops-control ``27766cf4``, with ``PROJECTS_ROOT`` at the parent of a clean
worktree of ``da9961d``, each under the shared deploy lock of the host. Both
``pyinfra-check`` plans changed only the source sync and the steps it
triggers (uv sync, migrate without migrations, collectstatic, search index,
restarts); no route, unit or ``.env`` change. No task result was ``READY`` or
``RUNNING`` before or after deploy-one. Verified on both hosts:
``wagtail-8.1.1.dist-info`` installed, web and worker run with new PIDs and
``NRestarts=0``, the journals of the new processes show no warning (the two
allauth deprecation warnings at worker start are gone), ``manage.py check``
on staging reports no issues and the login form still asks for ``login`` and
``password``. On production ``/show/``, ``/accounts/login/``, the MP3 feed and
``/sitemap.xml`` answered 200.

Rollback: deploy ``5968fb6`` the same way, under the host's deploy lock and
with the task result check before and after deploy-one; no database step.

2026-12-10 Podcast feed check and pp_72 duration
------------------------------------------------

``470612b`` to ``18fc8dd`` add ``manage.py podcast_feed_check`` (see "Podcast
Feed Check" above). No migration, no lockfile, settings or ``.env`` change.
Local gates: prek on the range; ``tests/test_podcast_feed_check.py`` and
``tests/test_feed_config.py`` on SQLite (25 passed); Sphinx build.

Deployed ``c75a6fa`` over ``29df763`` to staging (09:34 UTC), then the
follow-up ``11010c5`` (item authors as the feed renders them, episodes
without audio files skipped) to staging (09:41 UTC) and production (09:43
UTC) with ``just deploy-one python_podcast <host>`` from ops-control
``7496111d``, with ``PROJECTS_ROOT`` at the parent of a clean worktree of the
deployed commit, each under the shared deploy lock of the host. Every
``pyinfra-check`` plan changed only the source sync and the steps it
triggers; no route, unit or ``.env`` change. No task result was ``READY`` or
``RUNNING`` before deploy-one and none was ``RUNNING`` after it; web and
worker run with new PIDs and ``NRestarts=0``, no warning in the production
journals since the restart.

Command runs (staging with ``--settings=config.settings.staging``, production
with ``config.settings.production``), identical on both hosts: the check
found 3 problems in 1 podcast and 68 feed episodes: the iTunes artwork
``pp_itunes_artwork_3k.webp`` is not JPEG/PNG, ``itunes:author`` is empty in
all 68 items (django-cast's default feed repository keeps only the owner's
username; fix belongs to django-cast), and audio 83 of ``python-315`` (pp_72)
has no duration. The dry run listed audio 83 only and wrote nothing;
``--fill-missing-durations --apply`` probed it through CloudFront and stored
``1:10:04``; afterwards 2 problems remain (artwork, item authors). Verified:
on production and on staging (through the tailnet) the MP3, M4A, OGA and Opus
feeds answer 200 with 68 items and no empty ``itunes:duration`` (pp_72:
``1:10:04``), and the player JSON on ``/show/python-315/`` has ``"duration":
4204`` (before: ``null``). ``/show/``, ``robots.txt`` and ``/sitemap.xml``
answered 200.

Open: the owner uploads the podcast artwork as JPEG or PNG; the item authors
need the django-cast feed fix. Rollback: deploy ``29df763`` the same way; the
stored duration is content data and stays (to undo it, clear ``duration`` of
audio 83 in the Wagtail admin).

2026-12-10 WhiteNoise order, document allowlist, leftovers
----------------------------------------------------------

``577639c`` to ``344b15b`` list WhiteNoise once, directly after
``SecurityMiddleware`` in the production settings, limit Wagtail document
uploads to ``WAGTAILDOCS_EXTENSIONS``, write documents and staged bulk uploads
with a fixed ``Content-Type`` per extension (``python_podcast/core/storage.py``),
keep the bulk upload forms working with the allowlist and delete the tracked
leftovers of #15 (``.envs``, ``.idea``, Travis, ``analytics_cron.sh`` and
others); see ``docs/documents.rst``. No migration, no lockfile or ``.env``
change. Before the deploy production held one document (a ``.zip``) and no
staged upload, and no cron or timer on either host called
``analytics_cron.sh`` (read-only checks). Local gates: prek on the range; on
PostgreSQL 17 ``tests/test_document_extensions.py``,
``tests/test_production_middleware.py``, the other
``tests/test_production_*.py``, ``tests/test_csp.py`` and
``tests/test_transcript_storage_config.py`` (92 passed); Sphinx build.

Deployed ``c9f175c`` over ``fe8a6df`` on 2026-12-10 to staging (06:16 UTC)
and production (06:18 UTC) with ``just deploy-one python_podcast <host>`` from
ops-control ``b6d5053e``, with ``PROJECTS_ROOT`` at the parent of a clean
worktree of ``c9f175c``, each under the shared deploy lock of the host. Both
``pyinfra-check`` plans changed only the source sync and the steps it
triggers; no route, unit or ``.env`` change. No task result was ``READY`` or
``RUNNING`` right before deploy-one and none was ``RUNNING`` after it; web and
worker run with new PIDs and ``NRestarts=0``, no warning in the production
journals since the restart. The ``--delete`` sync removed the leftovers from
both site directories. Verified: a static file now carries
``Referrer-Policy: same-origin`` and ``Cross-Origin-Opener-Policy:
same-origin`` (before: only Traefik's HSTS and nosniff) and no CSP header, on
staging through the tailnet and on production; on the staging host the
production settings list WhiteNoise once after ``SecurityMiddleware``, a
``.html`` document fails validation and the storage writes
``documents/x.pdf`` sent as ``text/html`` as ``application/pdf`` (no object
written). On production ``/show/`` (MP3 feed first among the alternates), the
MP3 feed, ``robots.txt`` and ``/sitemap.xml`` answered 200.

Rollback: deploy ``fe8a6df`` the same way, under the host's deploy lock and
with the task result check before and after deploy-one; no database step.

2026-12-10 Feed autodiscovery
-----------------------------

``8cf4395`` to ``fe8a6df`` announce the podcast feeds for autodiscovery: every
page of the show in ``bootstrap5`` and ``pp`` lists ``<link rel="alternate">``
for the MP3 and M4A podcast feeds first, then the blog's RSS and Atom feeds
(``docs/seo.rst``); the ``pp`` list header links the MP3 feed and the
subscribe page under “Abonnieren”; enhanced navigation takes the
destination's feed links over (``persistent-player.js`` and its minified
build). No migration, no lockfile or settings change. Local gates: prek on the
range; on PostgreSQL 17 ``tests/test_pp_page_metadata.py``,
``tests/test_feed_config.py``, ``tests/test_canonical_and_sitemap.py`` and
``tests/test_newsletter.py`` (88 passed on ``fe8a6df``),
``tests/test_performance_assets.py``, ``tests/test_navigation_runtime.py`` and
``tests/test_navigation_assets_marker.py`` (with the above 203 passed on
``1b1dc32``; the JavaScript is unchanged since), and
``tests/e2e/test_enhanced_navigation.py`` (104 passed).

Deployed ``fe8a6df`` over ``32297af`` on 2026-12-10 to staging (06:09 UTC)
and production (06:12 UTC) with ``just deploy-one python_podcast <host>`` from
ops-control ``b6d5053e``, with ``PROJECTS_ROOT`` at the parent of a clean
worktree of ``fe8a6df``, each under the shared deploy lock of the host. Both
``pyinfra-check`` plans changed only the source sync and the steps it
triggers (uv sync, migrate without migrations, collectstatic, search index,
restarts); no route, unit or ``.env`` change. No task result was ``READY`` or
``RUNNING`` right before deploy-one, and no ``RUNNING`` row was left after it;
web and worker run with new PIDs, ``NRestarts=0``, no warning in the journals
of the new invocations. Verified: on staging (through the tailnet) and on
production ``/show/`` and an episode list the MP3, M4A, RSS and Atom feeds in
that order, in both themes; ``/impressum/`` lists none; the ``pp`` list
header shows “Abonnieren” with the MP3 feed; the MP3 and M4A podcast feeds
answered 200 with 68 enclosures each; the served
``persistent-player.min.js`` carries the feed link sync. On production
``curl -s https://python-podcast.de/show/ | grep 'rel="alternate"'`` names
the MP3 feed first; ``/show/``, the episode, the subscribe page,
``robots.txt`` and ``/sitemap.xml`` answered 200. The links name
``python-podcast.de`` on staging too, like its canonical links (the Wagtail
``Site`` there names the production host).

Rollback: deploy ``32297af`` the same way, under the host's deploy lock and
with the task result check before and after deploy-one; no database step.

2026-12-10 pp theme head, header, footer and page titles
--------------------------------------------------------

``175b113`` to ``b9c02e5`` remove the skeleton placeholders from the pp theme
(language, description, header, footer), align its title block with
bootstrap5 and give the flat pages, the pp error pages and the rate limit page
German titles; ``persistent-player.js`` (and its minified build) carries the
title language over on enhanced navigation. No migration, no lockfile or
settings change. Local gates: prek on the range, ``makemigrations --check``,
the affected tests on PostgreSQL 17 (370 passed),
``tests/e2e/test_enhanced_navigation.py`` (102 passed) and
``tests/e2e/test_persistent_player.py`` (16 passed).

Deployed ``b9c02e5`` on 2026-12-10 to staging (04:18 UTC) and production
(04:19 UTC) with ``just deploy-one python_podcast <host>`` from ops-control
``7493be3b``, with ``PROJECTS_ROOT`` at the parent of a clean worktree of
``b9c02e5``. The range also ships the canonical, sitemap and CSP commits
``e8077a6`` to ``b5fdce8`` of 2026-12-09, which have no entry here; before
this deploy ``/sitemap.xml`` and the report-only CSP header were already live
on production. Both ``pyinfra-check`` plans changed only the source sync and
the steps it triggers (uv sync, migrate without migrations, collectstatic,
search index, restarts); no route, unit or ``.env`` change. Verified: the
deploy's worker and HTTP checks passed on both hosts; on production (and on
staging through the tailnet) the about, impressum and privacy pages have their
titles, an episode in the pp theme has ``lang="de-DE"``, its description,
header and footer and no placeholder text; ``/show/``, the episode, the mp3
feed, ``robots.txt`` and ``/sitemap.xml`` answered 200.

Rollback: deploy ``b5fdce8`` (or ``cea6bee`` to also leave out the canonical,
sitemap and CSP range) the same way; no database step is needed.

2026-12-09 django-cast d46a0a64 (gallery signature lock, editor placeholders)
-----------------------------------------------------------------------------

``cea6bee`` moves django-cast ``develop`` from ``0ef9514f`` to ``d46a0a64`` in
``uv.lock`` (one line) and adds the CHANGELOG entry. The range ships three
django-cast commits: the gallery row lock before signature refreshes (a
demonstrated PostgreSQL race of two changes to one gallery), editor API
placeholders for stored paragraphs with inline media, and the explicit SHA-256
Voxhelm token fingerprint. No migration, settings, template, static file or
other dependency change.

Local gates: pytest on PostgreSQL 17 (Python 3.15.2): 874 passed, 1 skipped.

Deployed ``cea6bee`` over ``6054911`` on 2026-12-09 to staging (20:00 UTC)
and production (20:05 UTC) with ``just deploy-one python_podcast <host>`` from
ops-control ``8c392667``, with ``PROJECTS_ROOT`` at the parent of a clean
detached checkout of ``cea6bee``, each under the shared deploy lock of the host
held from the baseline check to the end of verification. Under the lock,
before deploy-one: all 362 tracked files of ``6054911`` matched on the host
(the only exact match among the recent commits); a file-level rsync dry run
with the deploy's excludes transferred only ``CHANGELOG``, ``uv.lock`` and
``docs/deploy.rst``; ``just pyinfra-check`` showed the source sync and the
steps it triggers (uv sync, migrate without migrations, collectstatic, search
index, restarts). No task result was ``READY`` or ``RUNNING``; the db worker
was stopped before deploy-one and no ``RUNNING`` row appeared. Results:
staging 22 and production 22 changed operations, no error. Verified on both hosts: ``uv.lock`` names ``d46a0a64`` and the venv's
django-cast ``direct_url.json`` names commit ``d46a0a64``; web and worker run
with new PIDs started after the deploy, ``NRestarts=0``, and the journals of
the new invocations hold no warning; ``/`` redirected to ``/show/``; ``/show/``, an episode, the mp3 feed,
``/cms/login/`` and ``robots.txt`` answered 200.

Rollback to ``6054911``, under the shared deploy lock of each host: stop
``python-podcast-db-worker.service`` (no task was ``READY`` or ``RUNNING`` before this
deploy; requeue a ``RUNNING`` row left by the stop only for an idempotent
task), then ``just pyinfra-check python_podcast <host>`` and ``just deploy-one python_podcast
<host>`` with ``PROJECTS_ROOT`` at the parent of a clean detached checkout of
``6054911``. Verify the venv's django-cast ``direct_url.json`` names
``0ef9514f``, new PIDs for both units and the smoke checks. No database or
static step: the range has no migration and no static file change.

2026-12-09 S3 storage backend outside the settings package
----------------------------------------------------------

``6054911`` moves ``CustomS3Boto3Storage`` to ``python_podcast.core.storage``.
The ``default``, ``production`` and ``cast_public_transcripts`` aliases named
``config.settings.local``, so resolving a storage on a host imported the
development settings and set template ``debug`` to ``True``. No migration and
no lock change. Local checks: prek on the changed files,
``tests/test_transcript_storage_config.py`` and ``tests/test_production_*.py``
(38 passed, 4 skipped).

Deployed ``6054911`` on 2026-12-09 to staging (19:21 UTC, over ``579f3c7``)
and then to production (19:23 UTC, over ``579f3c7``; the range also ships the
docs commit ``7b826d8``) with ``just deploy-one python_podcast staging`` and
``just deploy-one python_podcast production`` from ops-control ``e6236138``;
both ``pyinfra-check`` plans changed only the source sync. No database backup:
code only. Verified on both hosts: web and worker units active with
``NRestarts=0`` and no warning in their journals; with the host settings module
the three aliases resolve to ``python_podcast.core.storage.CustomS3Boto3Storage``,
template ``debug`` and the engine's debug stay ``False`` after resolving them
and ``config.settings.local`` is not imported; ``/show/`` and the mp3 feed
answer 200.

Rollback: the sequence under "2026-11-18" below with ``7b826d8``.

2026-12-09 django-cast 0ef9514f and the newsletter (kept off)
-------------------------------------------------------------

``579f3c7`` relocks django-cast ``develop`` from ``eebb9409`` to ``0ef9514f``
(nothing else in the lock changed) and adds the newsletter integration of
``docs/newsletter.rst``. django-cast adds the migration
``cast.0095_newsletter`` (new tables only). The newsletter stays off on both
hosts: no sender is allowed in the mailgun-relay policy yet, and turning it on
sends real confirmation mails. Local gates on PostgreSQL 17: prek on the
changed files, ``makemigrations --check`` and ``migrate`` on SQLite, the suite
without e2e (869 passed, 1 skipped; the four tests in
``tests/test_dev_recipes.py`` fail in the agent environment on ``bd8ec91`` as
well and are unrelated), Sphinx ``-W``.

Deployed ``579f3c7`` on 2026-12-09 to staging (18:12 UTC, last recorded
deploy there ``c479cb3``) and then to production (18:14 UTC, over ``12effdc``;
the range also ships ``bd8ec91``, docs and update checks only) with ``just deploy-one python_podcast
staging`` and ``just deploy-one python_podcast production`` from ops-control
``f82335dd``; both ``pyinfra-check`` plans changed only the source sync. A
production database backup ran before (Echoport run 8231); no task result was
``READY`` or ``RUNNING``. Verified on both hosts: the host's ``uv.lock``
names ``0ef9514f``, ``0095_newsletter`` is applied, no newsletter settings
row exists (off by default) and no subscriber; web and worker units active with
``NRestarts=0`` and no warning in their journals; ``/show/`` answers 200
without a signup form, ``/cast/newsletter/subscribe/show/`` answers 404 and
the privacy policy has the "Newsletter" section; on production an episode page
and the feed answered 200.

Rollback: the sequence under "2026-11-18" below with ``12effdc``. The newsletter
tables can stay; to remove them, run ``migrate cast 0094_previous_transcript_version`` before deploying the
old commit (restore point: Echoport run 8231).

2026-12-09 pp theme title and canonical
---------------------------------------

``e1e538c`` gives episode pages in the pp theme the title ``<SEO or page
title> (python-podcast)`` and an absolute canonical URL without query
parameters; the episode list falls back to its page title when its SEO title
is empty. ``12effdc`` fixes a README heading. No migration, no lockfile
change. Local gates on PostgreSQL 17: prek, the Webmention tests with
migrations (62 passed), the suite without e2e (865 passed, 1 skipped) and
``tests/e2e/test_dock_transitions.py`` plus
``tests/e2e/test_enhanced_navigation.py`` (162 passed). With SQLite as
``DATABASE_URL`` the four row-lock tests in
``python_podcast/pp/tests/test_convert_show_notes_command.py`` fail on
``c479cb3`` as well; on PostgreSQL they pass. The dependency checks above now
run the suite on PostgreSQL.

Deployed ``12effdc`` over ``c479cb3`` to production only (13:43 UTC) with
``just deploy-one python_podcast production`` from ops-control ``e1c5befe``.
Staging was not deployed: with that ops-control its plan would also have
rolled out the staging Basic Auth route of ``841191f3`` (PP-1), whose rollout
belongs to separate work. The production plan contained no route or unit
change. Verified: both units active with ``NRestarts=0``, no warning in their
journals, ``/show/`` and ``/show/python-315/`` answered 200, the episode title
carries the ``(python-podcast)`` suffix and its canonical link is
``https://python-podcast.de/show/python-315/`` also when the request has a
query string; ``/show/`` has the title ``Python Podcast``.

Rollback: deploy ``c479cb3``; no database step is needed.

2026-12-09 Django 6.1.4
-----------------------

``uv.lock`` moves Django from 6.1.2 to 6.1.4 (Django security release of
2026-12-02); the lock on the host differed from ``c479cb3`` only in the Django
entry. Django 6.1.4 ships the same app migration files as 6.1.2, and the site
adds none. Local gates on PostgreSQL 17: prek, the Webmention tests with
migrations (62 passed), the suite without e2e (863 passed, 1 skipped) and all
e2e browser tests (``just test-e2e``, 179 passed).

Deployed ``c479cb3`` over ``7da0ea6`` (the last recorded deploy; the host's
``uv.lock`` matched it) on 2026-12-09 to staging (13:21 UTC) and then to
production (13:23 UTC) from ops-control with ``just deploy-one python_podcast
staging`` and then ``just deploy-one python_podcast`` (exact command; without a HOST
argument ops-control deploys this service to production). The range also ships
``3a7a33a`` (removal of the unused cookiecutter Docker setup and its docs) and
``445764f`` (cleared notebook outputs); neither affects the running site.
Verified on both hosts: ``django-6.1.4.dist-info`` installed;
``showmigrations --plan`` shows 364 applied and none pending, as before the
deploy; both units active with ``NRestarts=0`` one minute after the restart;
no warning in either journal; ``/show/`` and an episode page answered 200.

Rollback: the sequence under "2026-11-18" below with ``445764f`` (its
``uv.lock`` equals the one deployed before, Django 6.1.2). No database step is
needed; the deploy applied no migration.

2026-12-01 django-cast 0.2.70
-----------------------------

``uv.lock`` moves django-cast ``develop`` from ``766c225f`` to ``eebb9409``,
the commit tagged ``0.2.70`` (GitHub release; the PyPI upload is pending).
Nothing else in the lock changed. django-cast adds no migration in this range
and ships rebuilt Vite bundles (new hashes only). The 0.2.70 upgrade actions
concern editor API clients, Voxhelm settings clients and primary/replica
routers; this site uses none of them (no ``DATABASE_ROUTERS``).

Local gates on PostgreSQL 17: prek, the Webmention tests with migrations (62
passed), the suite without e2e on Python 3.15.2 and 3.14 (862 passed each),
all e2e browser tests (179 passed), the core media gate (7 passed) and
Sphinx ``-W``.

Deployed ``7da0ea6`` over ``40a81e6`` on 2026-12-01 at 14:02 (owner release
approval in chat the same day). No task result was ``READY`` or ``RUNNING``
before it; ``just pyinfra-check python_podcast production`` showed only the
source sync; ops-control ran at ``6f635abb``. Verified after it: the host's
``uv.lock`` and the installed ``django_cast-0.2.70`` name ``eebb9409``; both
units are active with new PIDs and ``NRestarts=0``; ``manage.py check``
shows only the two allauth deprecation warnings; ``/show/``, an episode, the
MP3 and M4A feeds, ``/cms/login/``, ``robots.txt`` and
``/.well-known/nodeinfo`` answered 200 and the episode page serves the new
player bundle; the journal of both units held no warning after the restart.

Rollback: the sequence under "2026-11-18" below with the commit before this
change, including the clean static rebuild (the older Vite manifests would
otherwise stay behind). No database step is needed.

2026-11-30 Feed availability and visibility fixes (cast-react v0.0.13, cast-vue v0.0.30)
----------------------------------------------------------------------------------------

``uv.lock`` moves cast-react from ``v0.0.12`` (``6a6ea776``) to the Git tag
``v0.0.13`` (``33e2547e``) and cast-vue from ``v0.0.29`` (``157ca3ae``) to the
Git tag ``v0.0.30`` (``c8f4480e``); neither is on PyPI. Nothing else in the lock
changed. No migration and no settings change. cast-react offers and recommends
only feed formats that cover the whole public podcast catalogue (a mixed
MP3/M4A catalogue no longer links an incomplete M4A feed), keeps django-cast's
page size on reload and respects the trailing-slash setting. cast-vue requires
django-cast 0.2.67 so linked feeds list only public posts, and fixes player
state, archive play buttons, preview parameters, scroll restoration and a
duplicate cover. Templates, template tags and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-29 Blog feeds label and single cover (cast-vue v0.0.29)
---------------------------------------------------------------

``uv.lock`` moves cast-vue from ``3f273332`` (version ``0.0.28``) to the Git tag
``v0.0.29`` (``157ca3ae``, not on PyPI). Nothing else in the lock changed. No
migration and no settings change. In the Vue.js theme, written blogs without
audio label the header link and the feed page "Feeds" instead of "Subscribe"
(podcasts keep "Subscribe"), and a post whose body starts with its own cover
image no longer shows that image a second time as the thumbnail beside the
title. Templates, template tags and static bundles only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change.

2026-11-28 Theme layouts (cast-react v0.0.12, cast-vue 3f27333)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.11`` (``68b56333``) to ``v0.0.12``
(``6a6ea776``, Git tag, not on PyPI) and cast-vue from ``79283784`` to
``3f273332`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. The two themes
get their own post-list layouts: React shows the show (cover, title, podcast
apps, follow links) as a left column with the episodes as cards beside it;
Vue.js is a centred magazine column with a cover masthead, the newest episode
as the lead story and filters folded into a bar above the posts. Follow links
(Mastodon, LinkedIn, ...) now appear below the podcast apps and on the
subscribe page as well as in the footer. Vue.js list and post requests send
``theme=vue`` to the pages API. Templates, template tags and static bundles only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild.

2026-11-28 M4A recommendation (cast-react v0.0.11, cast-vue 7928378)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.10`` (``febd84bb``) to ``v0.0.11``
(``68b56333``, Git tag, not on PyPI) and cast-vue from ``c52e95c2`` to
``79283784`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. The subscribe
page of both themes recommends the most complete podcast feed and prefers M4A
(AAC) over MP3 when both cover every published episode; MP3 moves to the other
formats. The theme template tags run one extra aggregate query over the
podcast's episodes. Templates, template tags and the cast-vue static bundle only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild.

2026-11-27 Appearance menu (cast-react v0.0.10, cast-vue c52e95c)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.9`` (``6eee93f4``) to ``v0.0.10``
(``febd84bb``, Git tag, not on PyPI) and cast-vue from ``f71c75d5`` to
``c52e95c2`` (Git commit, not on PyPI; the version stays ``0.0.28``). Nothing
else in the lock changed. No migration and no settings change. Both themes
replace their light/dark cycle button with the same Appearance menu: the
header button shows the current choice (sun, moon or monitor) and opens Light,
Dark and System; System is the default and follows the device. The choice is
stored under the shared ``localStorage`` key ``cast-color-scheme`` and applied
by a small inline script before styles load; inline scripts carry
``csp_nonce`` when Django provides one. cast-vue also stops hidden gallery
dialogs in post bodies from covering the page. Templates and static bundles only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild.

Deployed ``bea1671`` on 2026-11-27 at 19:59 with ``just pyinfra-check python_podcast
production`` first, from an isolated clean ``PROJECTS_ROOT`` and ops-control
``14aae132``. Verified after it in Chrome and WebKit (phone and desktop, light and
dark) with React and Vue.js chosen on ``/show/`` and ``/show/feed/``: the header button
shows the setting and only opens the menu; Light, Dark and System apply,
persist and are set before the page paints on reload; keyboard selection
works; a choice made in React carries over to Vue.js; no console errors;
units active with ``NRestarts=0`` and no new journal warnings.

2026-11-27 cast-vue f71c75d
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``caa13867`` to ``f71c75d5`` (Git commit, not
on PyPI; the version stays ``0.0.28``). Nothing else in the lock changed. No
migration and no settings change. The Vue.js router uses the path of an
absolute blog URL as its base; python-podcast delivers a path already, so its
pages behave as before. Static bundle only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild.

Deployed ``8f80cef`` on 2026-11-27 at 19:15 with ``just pyinfra-check
python_podcast production`` first, from an isolated clean ``PROJECTS_ROOT``
and ops-control ``14aae132`` (``caa1386`` itself went live at 18:43 as ``8ac3444``).
Verified after it in a browser with Vue.js chosen (phone and desktop, light and
dark): pages load ``cast_vue/main-BB-OyYTZ.js`` and ``main-DaiSgm8b.css``; the
footer sits on the page background with a hairline in the content column;
episode links are ``/show/<slug>/``; no console errors and no horizontal
overflow.

2026-11-27 cast-vue caa1386
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``7684476d`` to ``caa13867`` (Git commit, not
on PyPI; the version stays ``0.0.28``). Nothing else in the lock changed. No
migration and no settings change. The Vue.js footer no longer paints its own
band and full-width rule; it sits on the page background with a hairline in
the content column. CSS and the rebuilt static bundle only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild; a reader who chose Vue.js then sees the
``7684476`` footer again.

2026-11-27 cast-vue 7684476
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``062fa8e7`` to ``7684476d`` (Git commit, not
on PyPI; the version stays ``0.0.28``). Nothing else in the lock changed. No
migration and no settings change. The Vue.js theme gets a "Subscribe" link in
the header, a row of podcast app links on the archive and below the episode
player, follow links in the footer, and ``/show/feed/`` becomes a subscribe
page with app buttons and copyable feed URLs. Templates, a template tag and
static assets only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild; a reader who chose Vue.js then sees the
``062fa8e`` look again.

Deployed ``21c7320`` on 2026-11-27 at 18:22 with ``just pyinfra-check
python_podcast production`` first, from an isolated clean ``PROJECTS_ROOT``
and ops-control ``14aae132``. Verified after it in a browser with Vue.js chosen
(phone and desktop, light and dark): the header shows "Subscribe" and leads to
``/show/feed/``; the archive shows the app row (Apple Podcasts, Overcast,
Pocket Casts, Spotify, YouTube, RSS; phones show three plus "More options");
episodes show the subscribe line below the player; the footer lists Feeds,
Mastodon, LinkedIn and E-Mail; the feed page's Copy button puts the MP3 RSS
URL on the clipboard; no horizontal overflow and no console errors. The feed
page answers 200 in all themes.

2026-11-27 cast-vue 062fa8e
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``cdc53e40`` to ``062fa8e7`` (Git commit, not
on PyPI; the version stays ``0.0.28``). Nothing else in the lock changed. No
migration and no settings change. The Vue.js theme's sort and site theme
selects, footer, theme chooser page and filter controls are restyled; the
footer theme select shows the theme that renders the page and offers "Keep
this theme" from a ``?theme=vue`` preview. Static assets and templates only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild; a reader who chose Vue.js then sees the
``cdc53e4`` look again.

Deployed ``cd5ca3d`` on 2026-11-27 at 17:26 with ``just pyinfra-check
python_podcast production`` first (ops-control ``8ff629a4``). Verified after
it: pages under ``?theme=vue`` load ``cast_vue/main-CowE9Zwe.js``; in a browser
(phone and desktop, light and dark) the sort and footer theme selects show
the inset chevron, Oldest first and back reorders the list and survives a
reload, the footer select shows Vue.js under ``?theme=vue``, and the theme
chooser marks Vue.js as current, without console errors. The other themes
answer 200 unchanged.

2026-11-27 cast-react v0.0.9
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.8`` (``14dd4f6d``) to ``v0.0.9``
(``6eee93f4``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. In browsers with customizable selects
(current Chrome and Safari) the Month, Order and Site theme menus open on a
solid surface in the theme's light or dark colours instead of the translucent
system menu; older browsers keep their built-in menus. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the system
menus again.

Deployed ``bd11951`` on 2026-11-27 at 19:04 with ``just pyinfra-check python_podcast
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in Chrome and Safari with React chosen
(phone and desktop, light and dark): the live page loads the 0.0.9 bundle, and
the Month and Site theme menus open on a solid surface in the page colours,
without console errors.

2026-11-27 cast-react v0.0.8
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.7`` (``78ecc24a``) to ``v0.0.8``
(``14dd4f6d``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. The header shows a labelled Subscribe link
(Feeds for written blogs), podcast blogs get app links (from
``CAST_FOLLOW_LINKS``; Overcast, Pocket Casts and Castro derived from the Apple
Podcasts id) on lists and episodes, the footer lists follow links, and the feed
page becomes a subscribe page. Static assets and templates only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.7
feed icon and plain feed page again.

Deployed ``628f7f3`` on 2026-11-27 at 18:35 with ``just pyinfra-check python_podcast
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in a browser with React chosen (phone
and desktop, light and dark): the header shows the labelled Subscribe (podcast)
or Feeds (blog) link, podcast lists and episodes show the app links, the feed
page shows the copyable feed address, and the footer lists the follow links.
The other themes answer 200 unchanged.

2026-11-27 cast-react v0.0.7
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.6`` (``e9beabd0``) to ``v0.0.7``
(``78ecc24a``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. Dropdowns draw their own arrow with room
to the right edge; the footer Site theme menu aligns with the header, stacks
on phones and also appears on Django-rendered pages (feed, transcript, plain
pages), except on the full theme chooser. Static assets and templates only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.6
controls again.

Deployed ``1af22e4`` on 2026-11-27 at 17:57 with ``just pyinfra-check python_podcast
production`` first, from an isolated clean ``PROJECTS_ROOT`` and a current
ops-control checkout. Verified after it in a browser with React chosen (phone
and desktop, light and dark): on the episode list the month and order dropdowns and the
footer Site theme menu show the inset arrow; the footer lines up with the
header and stacks on phones; choosing another theme there reloads the same page
in that theme. The theme chooser page shows no duplicate footer menu.

2026-11-27 cast-react v0.0.6
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.5`` (``b82b43cb``) to ``v0.0.6``
(``e9beabd0``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. List rows show only the post's overview
with a "Read more" link to the post page; the post page shows overview and
detail. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with the
commit before this change; a reader who chose React then sees the 0.0.5 list
again.

Deployed ``15918ae`` on 2026-11-27 at 17:17 with ``just pyinfra-check python_podcast
production`` first, from an isolated clean ``PROJECTS_ROOT``. Verified after
it: the host's ``uv.lock`` names cast-react ``v0.0.6``; the units are active
with ``NRestarts=0`` and their journal since the deploy holds no warning or
error. In a browser with React chosen (phone and desktop): the episode lists (first page, page 3, tag, month and search filters) and an episode
show only the overview with a Read more link, no detail part; the post page
shows overview and detail. The other themes answer 200 unchanged.

2026-11-27 cast-vue cdc53e4
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``785a147d`` to ``cdc53e40`` (Git commit, not
on PyPI; the version stays ``0.0.28``). Nothing else in the lock changed. No
migration and no settings change. The Vue.js theme's tag filter shows the
most-used tags with a tag search and an alphabetical index, the archive is a
year list that opens a year's months, and pages rendered by Django (feed page,
transcripts, theme chooser, error, flat and account pages) get the theme's
header, footer and styles. The blog list and post pages now extend the
theme's ``spa.html``; site templates that extend ``cast/vue/base.html`` with
``{% block content %}`` get the server-rendered layout. Static assets and
templates only.

Rollback: as under "2026-11-18" below with the commit before this change,
including the clean static rebuild; a reader who chose Vue.js then sees the
``785a147`` look again.

Deployed ``38505b7`` on 2026-11-27 at 14:26 with ``just pyinfra-check
python_podcast production`` first (ops-control ``6717d7a0``). Verified after
it: pages under ``?theme=vue`` load ``cast_vue/main-BV9bxGCU.js``; in a
browser with Vue.js chosen (phone and desktop, light and dark) the theme
chooser, the episode list with tag search and year filter, an episode, its
transcript, the feed page and Über uns/Impressum render in the theme's look
without console errors. The other themes answer 200 unchanged.

2026-11-27 cast-react v0.0.5
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.4`` (``8030bdad``) to ``v0.0.5``
(``b82b43cb``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. Tags and categories show the ten most-used
choices as pills; the rest open as a compact alphabetical index with counts
and a filter field. The custom date range folds below the month menu, list
rows show a cover only once, the phone header keeps navigation on one
scrolling line, and server pages use a centered column. Static assets only.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with
the commit before this change; a reader who chose React then sees the 0.0.4
look again.

Deployed ``1d93174`` on 2026-11-27 at 14:00 with ``just pyinfra-check python_podcast
production`` first. Verified after it: the host's ``uv.lock`` names cast-react
``v0.0.5``; the units are active with ``NRestarts=0`` and their journal since
the deploy holds no warning or error. In a browser with React chosen (phone
and desktop, light and dark): the episode list with the tag filter, the feed page, a transcript, Über uns and the theme chooser render in the theme's look. The other
themes answer 200 unchanged.

2026-11-27 cast-react v0.0.4
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-react from ``v0.0.3`` (``6a949de5``) to ``v0.0.4``
(``8030bdad``, from its Git tag). Nothing else in the lock changed. No
migration and no settings change. The release orders the tag and category
filters by post count (12 shown, the rest behind "Show all"), shows months as
one select grouped by year, and renders the feed page (``/show/feed/``),
transcript pages, the theme chooser and pages without a blog (Impressum,
Über uns, Datenschutz, account pages) with the theme's header and styles.
These pages load a small ``page`` entry from the same Vite manifest instead of
the React app; ``collectstatic`` picks it up. ``test_cast_react_theme.py``
checks for the new page layout instead of the old plain page.

Rollback: as under "2026-11-27 React theme (cast-react v0.0.3)" below, with
the commit before this change; a reader who chose React then sees the 0.0.3
look again.

Deployed ``e3f5502`` on 2026-11-27 at 13:13 with ``just pyinfra-check
python_podcast production`` first. Verified after it in a browser with React
chosen: the episode list with the filter panel, the feed page, a transcript,
Über uns and the theme chooser render in the theme's look.

2026-11-27 cast-vue redesign (785a147)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-vue from ``b82a2e62`` to ``785a147d``. It stays at
``0.0.28`` and comes from the pinned Git commit (not on PyPI). The lockfile
changes are limited to the cast-vue source and its project dependency entry.
The package ships its built Vite bundle and
``cast_vue/static/cast_vue/manifest.json``. ``collectstatic`` picks them up and
production ``DJANGO_VITE`` reads ``staticfiles/cast_vue/manifest.json``. No
migration. The redesign uses the site's existing settings, URLs and template
configuration. cast-vue now requires django-cast ``>=0.2.55`` and Python
``>=3.11``. The lock has django-cast ``0.2.70`` and the project requires
Python ``>=3.12``.

Rollback: the sequence under "2026-11-18" below with the commit before this
change, including the clean static rebuild. Otherwise the Vite manifest
from the redesign can survive the rollback.

Deployed ``9390c20`` over ``d08c9f7`` on 2026-11-27 at 12:29. No task result
was ``READY`` or ``RUNNING`` before it; ``just pyinfra-check python_podcast
production`` showed the source sync and its dependent steps; ops-control ran
at ``6717d7a0``. Verified after it: the host's ``uv.lock`` names cast-vue
``785a147d``; ``staticfiles/cast_vue/manifest.json`` points at
``main-Col8ctVI.js``; both units are active with ``NRestarts=0``. In a
browser, choosing Vue.js on ``/select-theme/`` shows the new episode list
(search and filters in the side column) and an episode with the new player,
chapters and transcript; the player plays the episode and keeps playing in
the bottom bar after going back to the list. Choosing Python Podcast again
restores the previous look; the other themes answer 200 (``?theme=`` for pp,
bootstrap5, react, bootstrap4 and plain). The journal since the deploy holds
only known notices (old-URL 404s, the HEAD body notice, the worker's
graceful shutdown and the allauth deprecation warnings at worker start).
The largest live audio API response is 0.46 MB, below the 2 MiB limit of
the new player's JSON reader.

2026-11-27 React theme (cast-react v0.0.3)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` adds cast-react ``v0.0.3`` (``6a949de5``, from its Git tag; it is
not on PyPI). Nothing else in the lock changed. ``cast_react`` joins
``INSTALLED_APPS``, ``CAST_CUSTOM_THEMES`` offers it as "React" and the
production ``DJANGO_VITE`` reads its manifest from
``staticfiles/cast_react/manifest.json``. The package ships its built bundle,
so ``collectstatic`` picks it up and no Node.js build runs on the host. No
migration. No blog changes its theme: React is only used where a reader picks
it in the theme chooser (stored in the session) or an editor sets it.

Deployed ``951697b`` over ``f920736`` on 2026-11-27 at 11:47. No task result
was ``READY`` or ``RUNNING`` before it; ``just pyinfra-check python_podcast
production`` showed the source sync and its dependent steps; ops-control ran
at ``9c555d76``. Verified after it: the host's ``uv.lock`` names cast-react
``v0.0.3`` (``6a949de5``); both units are active with ``NRestarts=0``;
``/show/``, ``/about/`` and ``robots.txt`` answered 200. In a browser the
theme chooser offers React; choosing it shows the episode list and an episode
with its player, chapters and hosts, and the player plays the episode;
``/about/``, ``/impressum/``, ``/datenschutzerklaerung/``, the chooser page
and the login page still render; choosing Python Podcast again restores the
previous look. The other themes answer 200 unchanged (``?theme=`` for pp,
bootstrap5, vue, bootstrap4 and plain). The journal since the deploy holds
only known notices (``/favicon.ico`` 404, the HEAD body notice, the two
allauth deprecation warnings at worker start).

Rollback: the sequence under "2026-11-18" below with the commit before this
change, including the clean static rebuild. No database step is needed,
unless an editor has since saved React as a theme: first check ``manage.py
shell`` for ``Blog.objects.filter(template_base_dir="react")`` and
``TemplateBaseDirectory.objects.filter(name="react")`` (both in
``cast.models``) and set any match back to its previous theme in the Wagtail
admin and publish it (a draft leaves the live theme on React), then rerun the
queries; django-cast keeps using a stored ``react`` after the package is
gone. A reader whose session still names ``react`` falls back to the site's
theme on its own.

2026-11-27 django-cast 766c225f, cast-bootstrap5 44aece3, django-indieweb 47a983a
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-cast ``develop`` from ``d4f29f33`` to ``766c225f``
(still 0.2.70 development state; release notes ``docs/releases/0.2.70.rst``),
cast-bootstrap5 from ``8a11f2b`` to ``44aece3`` and django-indieweb
``develop`` from ``3faf52a`` to ``47a983a``. Nothing else in the lock changed.
No package adds a migration in these ranges; django-cast and cast-bootstrap5
ship new Vite bundles and manifests.

Visible effects: a podcast feed cache miss no longer issues one storage
request per enclosure (sizes read from storage are stored with their file
name after the request commits), the "Cache file sizes" admin action no
longer overwrites concurrent editor changes, chapter saves no longer reuse
rolled-back IDs, several transcript editor fixes, replaced theme-switcher
controls show the current colour mode, and django-indieweb drops only an
out-of-range Webmention date instead of failing and ignores an ``#author``
link to another page. The upgrade actions in django-cast 0.2.70 concern the
editor API, Voxhelm settings clients and primary/replica routers; this site
uses none of them (no ``DATABASE_ROUTERS``).

Local gates on PostgreSQL 17: prek, the Webmention tests with migrations (62
passed), the full suite on Python 3.15.2 and 3.14 (807 passed each, the known
hanging ``test_stalled_phase_is_interrupted_and_resources_close``
deselected), the dock/navigation browser tests (152 passed), Sphinx ``-W``
and the core media gate (7 passed).

Deployed ``bacf947`` over ``88ee7f0`` on 2026-11-27 at 08:41 (owner approval
in chat the same day). It also shipped the show-note converter changes
``1f873f5`` and ``fae75db`` of the manually run ``convert_show_notes``
command. No task result was ``READY`` or ``RUNNING`` before it; ``just
pyinfra-check python_podcast production`` showed only the source sync;
ops-control ran at ``49b3ab74``. Verified after it: the host's ``uv.lock``
names the three new revisions; both units are active with new PIDs and
``NRestarts=0``; ``/``, ``/show/``, an episode, its transcript page, the M4A
and MP3 feeds, ``/cms/login/`` and ``robots.txt`` answered 200 and the
static CSS/JS of the episode page answered 200; the journal of both units
held no error for the first ten minutes and no warning that was not already
logged before the deploy (the two allauth deprecation warnings at worker
start, the HEAD body notice, a 403 on ``/api/audios/`` and 404s for unknown
URLs).

Uncached feeds (cache-busting query, five runs, time to first byte): M4A
0.44-0.55 s, MP3 0.43-0.53 s, the same as before the deploy (0.44-0.60 s).
All audio sizes were already bound by the "Cache file sizes" admin action on
2026-11-26, so this release only keeps them bound; the remaining time is the
feed rendering itself.

Rollback: the sequence under "2026-11-18" below with ``88ee7f0``, including
the clean static rebuild (the older Vite manifests would otherwise stay
behind). No database step is needed.

2026-11-26 robots.txt for the episode index filter URLs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Deployed ``88ee7f0`` over ``c03be33`` on 2026-11-26 at 16:40 as a routine
code-only deploy. ``robots.txt`` now disallows the episode index filter
parameters ``date_facets``, ``tag_facets`` and ``category_facets``, as first
(``/*?tag_facets=``) or later (``/*?*&tag_facets=``) query parameter; crawlers
walked every filter combination (about a quarter of all requests). The deploy
also shipped every change merged since ``c03be33``: the show-note converter
fixes of the manually run ``convert_show_notes`` command, the Fediverse proxy
trying another address when socket creation fails, and script/test-only
changes (legacy backup staging checks, core media gate). No migration, settings,
dependency or unit change; ``just pyinfra-check python_podcast production``
showed only the source sync; ops-control ran at ``8ff629a4``. No task result was
``READY`` or ``RUNNING`` before it. The command was not run.

Verified after the deploy: ``https://python-podcast.de/robots.txt`` serves the
new rules; ``/show/``, its second page, an episode, the MP3 feed and
``/cms/login/`` answered 200 (``/`` redirects to ``/show/`` as before); both
units are active with ``NRestarts=0``; their journal since the deploy holds no
warning or error.

Rollback: the sequence under "2026-11-18" below with ``c03be33``. No database
step is needed.

2026-11-25 django-cast d4f29f33, cast-bootstrap5 8a11f2b, django-indieweb 3faf52a
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-cast ``develop`` from ``e0c632ad`` to ``d4f29f33``
(0.2.70 development state; release notes ``docs/releases/0.2.70.rst``),
cast-bootstrap5 from ``b7f16729`` to ``8a11f2b`` (gallery opening fixes) and
django-indieweb ``develop`` from ``7ab7a8ef`` (before 0.7.0) to ``3faf52a``
(0.7.1 plus the unreleased 0.7.2 changes). Nothing else in the lock changed.
django-cast adds no migration in this range. django-indieweb adds
``indieweb.0032`` (two nullable columns) and ``indieweb.0033``
(``failure_attempts``, a JSON column with default ``{}``) on
``WebmentionOutboundTarget``; the deploy's ``migrate`` applies them.

Upgrade actions, checked for this site: the upgrade actions listed in
django-cast 0.2.70 concern programmatic editor API and Voxhelm settings
clients, which this site does not use. Other changes in this range are
visible to readers, for example a single stable podcast RSS
``lastBuildDate`` taken from stored publication dates and the gallery
opening fixes of cast-bootstrap5. django-indieweb's system checks change in
this range: ``indieweb.E004`` (malformed endpoint rate limits; at runtime an
invalid limit is logged and not applied) and ``indieweb.E005`` (a
non-boolean WebSub signature policy) are new after 0.7.1, and the existing
``indieweb.E001`` for Micropub canonical origins now also rejects empty query
and fragment delimiters. This site sets only ``INDIEWEB_RATE_LIMITS`` of the
affected settings, and ``manage.py check`` reports no ``indieweb`` issue.

Local gates on Python 3.15.2 with PostgreSQL 17: prek, the Webmention tests
with migrations (62 passed), the full suite (720 passed, the known hanging
``test_stalled_phase_is_interrupted_and_resources_close`` deselected), the
dock/navigation browser tests (152 passed), Sphinx ``-W``, the full suite on
Python 3.14 (720 passed) and the core media gate (7 passed).

Deployed ``c03be33`` on 2026-11-25 at 17:10 (owner approval in chat the same
day; it also shipped every python-podcast change merged since the previous
deploy). No task result was queued before it. The deploy also applied the
pending unit drift (``RuntimeDirectory=django-site/python-podcast`` and
``XDG_RUNTIME_DIR``). Verified after it: the host's ``uv.lock`` names the three
new revisions; ``indieweb.0032``/``0033`` are applied; ``manage.py check``
reports only the two known allauth deprecation warnings; both units run with
``NRestarts=0``; ``/show/``, an episode, the MP3 feed, the episode's transcript
page and ``/cms/login/`` answered 200 and the static CSS/JS they reference
answered 200; the journal of both units held no warning or error for the
first ten minutes.

Rollback: the sequence under "2026-11-18" below with the previous commit.
The old code does not know ``failure_attempts`` (a non-null column without a
database default). If ``indieweb.0033`` was applied, then after both units
have stopped (step 1, under the deploy lock) and before redeploying the old
commit, reverse it with the new code that is still installed, as the
``python-podcast`` user with the site ``.env``: ``manage.py migrate indieweb
0032``. This drops the per-attempt failure history and keeps the aggregate
failure count, so the old code can insert outbound targets again and a later
upgrade does not count stale attempts.

2026-11-18 Wagtail 8.1 and django-cast e0c632ad
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves Wagtail from 8.0.1 to 8.1 (``pyproject.toml`` now allows
``>=8.1,<8.2``), django-cast ``develop`` from ``c290ec1a`` to ``e0c632ad``
(release 0.2.68 plus the 0.2.69 version bump, the revision the homepage runs)
and draftjs-exporter from 7.1.0 to 7.3.1 (Wagtail 8.1 requires
``>=7.3.0,<8.0``).
django-cast no longer depends on ``python-dateutil`` directly; nothing else in
the lock changed. Neither package adds migrations in this range: the 196
numbered migration files of the Wagtail apps this site installs are
byte-identical between the 8.0.1 and 8.1 wheels, and django-cast stays at
``cast.0094``.

Wagtail 8.1 upgrade considerations, checked for this site:

* Python 3.10 support is dropped; the site runs on Python 3.15.2.
* The internal admin API ``/cms/api/main/`` and the ``construct_admin_api``
  hook are replaced by ``/cms/api/explorer/<id>/``. The site has no
  ``wagtail_hooks.py`` and does not call the old API.
* Pages with an ``ajax_template`` now send ``Vary: X-Requested-With``. No page
  model of this site or django-cast defines one.
* Sitemaps include all locales with ``WAGTAIL_I18N_ENABLED``, which is off;
  the sitemap (``docs/seo.rst``) lists the default locale only.
* Redirects are only auto-created when live pages move or are renamed, not
  drafts (``WAGTAILREDIRECTS_AUTO_CREATE = "always"`` restores the old
  behaviour). The default is kept.
* On Django 6.1 Wagtail sends admin mail through ``mailers.default``. Without
  ``MAILERS`` Django builds it from ``EMAIL_BACKEND``, so production keeps the
  Mailgun backend (checked under production settings). Moving to ``MAILERS``
  is separate work.

django-cast upgrade actions between ``c290ec1a`` and ``e0c632ad``, checked for
this site:

* Configured ``cast_public_transcripts`` and ``cast_voice_references`` storages
  now fail loudly instead of falling back to other storages. Both are
  configured here; on production both initialize (the S3 transcript storage
  with its bucket, the voice references on the local filesystem).
* Theme discovery only looks at ``<template-root>/cast/<theme>/``. The offered
  themes (bootstrap4, plain, vue, bootstrap5, pp) are the same before and after.
* Comment posting only accepts Wagtail page targets unless
  ``CAST_COMMENTS_ALLOWED_TARGET_MODELS`` opts in others. Comments here are on
  episodes and posts, so the setting stays unset.
* The modal facet counts need SQLite or PostgreSQL and a search backend that
  returns a database queryset; production runs PostgreSQL with Wagtail's
  default database search backend.
* Galleries are limited to 500 images; the largest gallery here has one.
* No ``cast/audio``, ``cast/video`` or ``cast/transcript`` ``confirm_delete.html``
  overrides exist, so the new delete confirmation field needs no template
  change. New transcript uploads need ``.json`` or ``.vtt`` extensions.
* The development styleguide (``config/settings/local.py``) now admits remote
  media only from allowed origins; extra CDN origins go into
  ``CAST_STYLEGUIDE_REMOTE_ALLOWED_ORIGINS``. Production does not enable it.

Local gates on Python 3.15.2 with PostgreSQL 17: 610 tests passed (one skipped
test needs ``--migrations`` and passed in that mode), the 167 browser tests
(``just test-e2e``) and the core media gate passed, as did
``makemigrations --check``, prek and ``pip-audit`` of the exported lock. Under
production settings ``check`` reports the same issues as before, ``migrate
--plan`` plans nothing and ``collectstatic --clear`` post-processes all files.
A database migrated and seeded with synthetic blog, podcast, image, gallery,
audio and transcript content under the old lock migrated with "No migrations to
apply" under the new one, with an identical ``showmigrations`` and the same
responses for pages, feeds and the admin. In a browser, the admin page explorer
loaded its pages from the new endpoint without JavaScript errors or missing
static files.

Deploy with the usual ``just deploy-one python_podcast production`` from
ops-control. Before it, check that no task result is ``READY`` or ``RUNNING``
(images, transcripts, incoming Webmentions): the deploy restarts
``python-podcast-db-worker.service``, and a task that runs longer than the
unit's 90-second stop timeout is killed and its row stays ``RUNNING``. If a
task is pending, deploy later.

Rollback: redeploy the previous commit with a clean static rebuild; no
database step is needed. Hold the shared deploy lock on the host for the whole
sequence (``python -m pyinfra_support.deploy_lock acquire production`` in
ops-control, export ``OPS_CONTROL_DEPLOY_LOCK=production=<token>`` so the
nested ``just deploy-one`` accepts it, release afterwards):

1. As root stop ``python-podcast.service`` and
   ``python-podcast-db-worker.service``, then look at the task results. A
   rollback does not wait for an empty queue: ``READY`` rows stay queued and
   the restarted worker runs them. A task still running when the worker
   stopped finishes within the 90-second stop timeout or is killed. A row
   still ``RUNNING`` after both units stopped is not picked up again: report
   it with its id, task path and start time to the site owner and edit
   nothing. Whether its work completed and needs redoing (a transcript
   generation, a Webmention) is a separate decision; this rollback does not
   retry anything.
2. As the ``python-podcast`` user empty
   ``/home/python-podcast/site/staticfiles`` (what ``collectstatic --clear``
   does; it only holds collected files).
3. In ops-control run ``just deploy-one python_podcast production`` with
   ``PROJECTS_ROOT`` set to a directory whose ``python-podcast`` subdirectory
   is a clean checkout of the previous commit. Its ``collectstatic`` fills the
   empty directory from the old packages, and the deploy starts both units
   again. Check each unit with its own ``systemctl is-active``.

The deploy's plain ``collectstatic`` skips a source file that is not newer
than the collected copy. The site's virtualenv hardlinks files from the uv
cache, so the older packages carry the cache's older timestamps. Without the
clean rebuild a rollback would keep the Wagtail 8.1 and django-cast static
files, including ``cast/vite/manifest.json``, next to a ``staticfiles.json``
for the old lock. The units stay stopped until the deploy starts them, because
WhiteNoise indexes the static files at startup and fails on a file removed
under it.

The first forward deploy is not affected: Wagtail 8.1 and django-cast
``e0c632ad`` were never installed for this user, so they are unpacked into
the cache freshly and are newer than the collected files. A forward deploy
after a rollback, or a retry after a deploy that stopped during
``collectstatic``, is affected the same way, so it needs the same sequence
with the intended commit.

2026-10-29 Python 3.15.2
~~~~~~~~~~~~~~~~~~~~~~~~

ops-control now deploys this site on Python 3.15.2 (previously 3.15.1) with uv
0.13.6, the first uv release that can install 3.15.2. The lock and application
code are unchanged, and CI tests 3.15.2 instead of 3.15.1. The interpreter is
installed by ops-control's runtime step before the normal deploy. The deploy
restarts the web and worker processes only when it syncs changed files or
dependencies; the new interpreter alone does not trigger a restart, so check
afterwards that both processes run 3.15.2 and restart them if not. Django and
Wagtail upstream support for Python 3.15 is unchanged from the 2026-10-24 note.

2026-10-21 certifi security update
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` advances certifi from ``2026.7.22`` to ``2026.10.19`` and pip from
``26.2.1`` to ``26.2.2`` for the eMudhra/emSign CA compromise
(`GHSA-6q48-6c7w-9gw2
<https://github.com/certifi/python-certifi/security/advisories/GHSA-6q48-6c7w-9gw2>`_).
``pyproject.toml`` now requires ``certifi>=2026.10.19`` so a later relock cannot
resolve an affected bundle. No other package changed. Deploying an earlier
commit or lock reinstalls the affected certifi and pip versions; restart the
application after syncing so running processes load the new bundle.

2026-10-24 framework security patches
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The lock updates only Django 6.1.1 to 6.1.2 and Wagtail 8.0 to 8.0.1. All other
locked packages and Git revisions remain unchanged, including django-cast
``ddcc44d9`` (0.2.68), certifi 2026.10.19 and pip 26.2.2. Do not deploy an older
lock that lowers those certificate trust fixes.

Python 3.15.1 is configured separately by ops-control; this application lock
alone does not upgrade a host interpreter. Testing this maintenance stack does
not extend official runtime support: Django's Python 3.15 support is expected in
6.1.3, and Wagtail's published support matrix currently stops at Python 3.14.
Use the exact qualified source/controller and stage the rollout before production.
Keep fresh database and host-local private-media recovery evidence before any
migration; a code rollback does not reverse schema or stored transcript changes.

2026-10-24 image, API and notebook security follow-up
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On top of the framework patch, the lock advances only Pillow 12.3.0 to 13.0.0,
Django REST framework 3.18.1 to 3.18.3 and development-only nbconvert 7.17.1 to
7.17.2. Cast's Git revision and the certifi/pip trust fixes remain unchanged.
Pillow 13.0.0 addresses the image-decoder advisories affecting 12.3.0, including
`FPX JPEG decoding <https://github.com/python-pillow/Pillow/security/advisories/GHSA-5x8w-8jj5-q52h>`_.
DRF first fixes the `JSON charset issue
<https://github.com/encode/django-rest-framework/security/advisories/GHSA-3547-9m27-7rxg>`_
in 3.18.2; 3.18.3 also restores the compatibility of ``order_by_precedence``.
nbconvert 7.17.2 fixes `export filename traversal
<https://github.com/jupyter/nbconvert/security/advisories/GHSA-pjvx-prjx-h659>`_;
it is a developer notebook tool, not installed in the production app venv.

Black stays at locked 26.5.1: its reported GitHub Action advisory names only
26.9.0 and 26.10.0, and this repository does not use that Action. Dependency
alert counts and maintainer severity/ranges can differ; these updates are not
a claim that every open alert describes an exposed production code path.

Qualification must exercise actual Python 3.15.1, supported image round trips,
EXIF orientation, Wagtail/Willow renditions, rejected compressed JSON charsets,
valid JSON and malformed input, notebook export containment and the full app
suite. Keep staging-before-production deployment and the recovery prerequisites
above; tests do not broaden upstream Python support claims.

2026-10-17 django-cast develop refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` advances only django-cast from ``704a60aa`` to ``ddcc44d9``
(0.2.68 development). It adds transcript glossary snippets, private correction
sidecars and editor review, preserves approved speaker mappings when transcript
text changes, and omits the speaker-count hint for known-speaker Voxhelm jobs.

Deploy with migrations ``cast.0084`` through ``0086``. Migration ``0084`` reads
existing stored transcript files to backfill source fingerprints; retain a fresh
database backup before deployment. The corrections sidecar uses the private
voice-reference storage backend. Existing transcripts are not automatically
glossary-corrected by the migrations; corrections run on future Voxhelm imports
or through ``apply_transcript_glossary``. Rolling code back does not undo
transcript edits or remove the added schema.

Validation: 360 application tests passed on PostgreSQL 17 with ``--migrations``
(49 browser tests deselected), all prek hooks passed, and
``makemigrations --check --dry-run`` found no changes. An isolated Python 3.15
production environment passed system checks with the existing allauth
deprecation warnings and showed only the three expected pending Cast migrations.

The refresh was deployed on 2026-10-17 from a working tree without committing
the lock. The production deploy of ``8aaa4dd`` on 2026-10-19 therefore
installed ``704a60aa`` again. The migrations stayed applied, the code did not
match them, and transcript corrections and source fingerprints were missing.
This commit records the lock and was deployed the same day. **Deploy only from
a commit that contains the lock you mean to ship.**

2026-10-15 Python 3.15
~~~~~~~~~~~~~~~~~~~~~~

Production moves from Python 3.14.8 to 3.15.0. The interpreter is set in
ops-control (``wagtail_python_version`` in
``playbooks/deploy-python-podcast.yml``); the ops-library ``wagtail_deploy``
role installs it with uv, rebuilds the virtualenv when the version differs and
runs ``uv sync --frozen``. Expect a short outage while the virtualenv is
rebuilt.

* ``uv.lock`` moves pydantic to 2.14.1, pydantic-core to 2.50.1, markupsafe to
  3.0.4, rcssmin and rjsmin to 1.3.0, which ship Python 3.15 wheels, and
  django-indieweb ``develop`` from ``dc6365af`` to ``c1918dc6``. No migration.
* The django-indieweb update limits request bodies on the IndieAuth
  authorization and token endpoints. This site routes only the Webmention
  endpoint and its status URL, so nothing changes here.
* PyYAML (a development dependency through Jupyter) has no 3.15 wheel yet and
  is built from source during ``uv sync`` on the host; the host has a C
  compiler.
* CI tests on Python 3.14 and 3.15 with uv 0.13.1 (3.15.0 needs uv 0.13.0 or
  later); lint and the dock transition browser tests run on 3.15.
* Django 6.1 and Wagtail 8.0 do not list Python 3.15 as supported yet. The
  tests pass on 3.14.8 and 3.15.0 against PostgreSQL 17 (38 with
  ``--migrations``, then 355 passed and 1 skipped), as do the 12 dock
  transition browser tests on 3.15.0.

Rollback: set ``wagtail_python_version`` back to ``"3.14.8"`` in ops-control
and deploy again; the role rebuilds the virtualenv on 3.14. The lock works on
both versions.

2026-10-14 library refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-cast ``develop`` from ``5ac84fbd`` to ``704a60aa``,
django-indieweb ``develop`` from ``9726be2d`` to ``dc6365af`` and
cast-bootstrap5 ``main`` from ``88134d96`` to ``9fba4b2d``. No other locked
package changed. None of the updates has a migration or needs a settings change.

* django-cast writes internal page links in feed item descriptions as absolute
  URLs, so they resolve in podcast apps and feed readers. Voxhelm status polls
  retry lost connections until the job deadline instead of failing the job.
  Applying speaker suggestions names a guest without a voice reference from the
  leftover diarization label when the assignment is unambiguous.
  ``media_stale`` now skips files younger than 7 days
  (``CAST_MEDIA_STALE_MIN_AGE_DAYS``) or of unknown age and re-checks age and
  references before each deletion. Nothing here runs it on a schedule.
* django-indieweb falls back to ``GET`` when outbound Webmention discovery gets
  an error answer to ``HEAD``. Its other behaviour changes (``create`` scope
  for multipart Micropub, ``404`` for rejected WebSub callbacks, fail-closed
  ``INDIEWEB_LOG_REDACTION``) concern views this site does not route and a
  setting it does not set.
* cast-bootstrap5 ships a compiled German catalog, so its theme strings appear
  in German here (``LANGUAGE_CODE`` is ``de-DE``), and sets ``<html lang>`` from
  the active language. This site's ``cast/bootstrap5/base.html`` extends the
  theme's template, so its pages now declare German instead of ``en``.

2026-10-13 library refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-indieweb ``develop`` from ``c7b8da62`` to ``4022366f``,
django-cast ``develop`` from ``8205bc48`` to ``5ac84fbd`` (0.2.68 development),
cast-bootstrap5 ``main`` from ``d0ea6879`` to ``88134d96``.
No other locked package changed. None of the updates has a migration.

One setting is new: ``config.settings.production`` sets
``INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS`` from ``DJANGO_NUM_PROXIES`` (default
``1``), so django-indieweb rate limits count the client address that Traefik
appends to ``X-Forwarded-For`` and not Traefik's own address. Local and test
settings keep the library default ``0`` (``REMOTE_ADDR``).

**Check before deploying:** django-cast now takes the Voxhelm API base and
token as a pair from one level: the Wagtail ``Voxhelm settings`` of the site
if either field is filled, otherwise the Django settings, otherwise the
environment. A site that has only one of the two Wagtail fields filled no
longer inherits the other from the environment, and transcript generation is
disabled for it. Before the deploy, open ``Settings -> Voxhelm settings`` for
every site and make sure that either both fields are blank (deployment
credentials are used) or both are filled. Changing the API base in Wagtail now
requires re-entering the token; saving with both fields blank removes the
stored token.

* django-indieweb analyses at most two received Webmention documents at a
  time per lock directory (``INDIEWEB_WEBMENTION_PARSE_MAX_CONCURRENT``). A
  further one waits up to 1 s for a slot; after that a synchronous receive
  answers ``503`` with ``Retry-After: 1``. An already verified mention keeps
  its state; a new submission is left as a ``pending`` row. Fetching a
  source or Vouch document has a total budget of 15 s
  (``INDIEWEB_WEBMENTION_FETCH_TOTAL_TIMEOUT_SECONDS``); a source that sends
  its body too slowly is marked ``failed``. Relative links in a source are
  resolved against the fetched source URL, so posts on this site can mention
  each other with relative links; documents containing ``<base`` still match
  on absolute links only. All new settings stay at their defaults.
  When this was written the project did not route any django-indieweb URL.
  The receiving endpoint is routed since; see `Receiving webmentions`_.
* django-indieweb keeps the complete ``next`` URL, including the
  authorization parameters, when IndieAuth or token management redirects to
  the login page.
* A follow-up on the same day moves django-indieweb ``develop`` from
  ``4022366f`` to ``9726be2d``; no other locked package changed and there is
  no migration or settings change. Its endpoint rate limit now stores the
  count and the window deadline together, so the configured window is fixed
  from a client's first request and no longer extends while the client keeps
  sending on a file-based cache; ``Retry-After`` is the time left to that
  deadline. Counting stays best-effort under simultaneous requests. The
  counters use a new cache key namespace, so every client starts with a
  fresh allowance after the upgrade. When this was written no
  ``INDIEWEB_RATE_LIMITS`` were configured and no django-indieweb URL was
  routed; both changed with `Receiving webmentions`_.
* django-cast leaves view-restricted pages, and pages below them, out of the
  navigation links of blog, post and feed pages, for signed-in visitors too.
  Feed descriptions are rendered with the default theme of the blog or site
  and ignore a visitor's session, query or preview theme.
* django-cast answers HTMX theme-selector requests with the plain fragment
  when a theme has no ``select_theme.html``, and ``manage.py check`` reports
  missing optional theme templates as ``cast.W002`` warnings.
  ``Transcript.rewrite_speaker_labels`` also renames generic ``Speaker N:``
  cue prefixes.
* cast-bootstrap5 ships rebuilt bundles, so ``collectstatic`` picks up new
  hashed assets. A Podlove player that fails to load shows a message and a
  ``Retry loading player`` button instead of loading forever. The color mode
  choice applies for the rest of the page session when the browser refuses to
  store it. Search suggestions give up after 5 s and say so; submitting the
  search still works. Consecutive plain blockquotes merge only when nothing
  but whitespace separates them and they carry no attributes such as ``cite``
  or ``id``.

2026-10-12 security library refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-indieweb ``develop`` from ``289ea25a`` to ``c7b8da62``,
django-cast ``develop`` from ``95965b91`` to ``8205bc48`` (0.2.68 development),
cast-bootstrap5 ``main`` from ``4ed370aa`` to ``d0ea6879`` and cast-vue ``main``
from ``a0db14fb`` to ``0e1d408b``. No other locked package changed. None of the
updates has a migration, and no settings change is needed.

* django-indieweb parses fetched Webmention source and Vouch documents in a
  short-lived child process, ``python -m indieweb.webmention_parse_worker``,
  one per fetched document. The child limits itself to 512 MiB of address
  space and 20 s of CPU time; the receiving process ends it after 30 s. Over a
  limit the Webmention is marked ``failed`` and nothing from the document is
  stored. The ``INDIEWEB_WEBMENTION_PARSE_*`` settings stay at these defaults.
  When this was written no Webmention endpoint was exposed. It is now (see
  `Receiving webmentions`_), and the child process is started by the
  ``cast_transcripts`` database worker, not by gunicorn. The ``wagtail_deploy`` units
  (``NoNewPrivileges``, ``PrivateTmp``, ``ProtectSystem=strict``) have no
  system call filter, memory limit or task limit that would stop the child or
  its ``setrlimit`` calls, and gunicorn runs from the same virtualenv.
* django-cast limits comment posting to ``CAST_COMMENTS_POST_RATE_LIMIT`` posts
  (default 20) per ``CAST_COMMENTS_POST_RATE_WINDOW`` seconds (default 600) per
  logged-in user or anonymous client address and answers further posts with
  ``429`` and ``Retry-After``. Both settings stay at their defaults. The
  client address comes from ``REST_FRAMEWORK["NUM_PROXIES"]``
  (``DJANGO_NUM_PROXIES``, default ``1``), which matches Traefik as the only
  reverse proxy; see :doc:`login_rate_limits`. The counters live in the
  ``default`` cache.
  The production ``default`` cache is a file cache with Django's default
  ``MAX_ENTRIES`` of 300. When it is full, culling removes entries at random,
  which can drop a counter and reset that client's budget early.
* django-cast ``media_replace --yes`` and ``recalc_video_posters`` now exit
  non-zero when at least one item failed, and ``media_backup`` has a new
  ``--refresh-changed`` option. No deploy step or scheduled job here runs these
  commands.
* cast-bootstrap5 and cast-vue ship rebuilt bundles (gallery metadata and modal
  focus fixes; comment drafts and list state fixes), so ``collectstatic`` picks
  up new hashed assets.

The 269 application tests passed on Python 3.14.8 against PostgreSQL; browser
tests were not run. ``makemigrations
--check`` reported no changes.

2026-10-12 cast-bootstrap5 refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves cast-bootstrap5 ``main`` from ``bcd0b513`` to ``4ed370aa``. No
other locked package changed. The source conflict that kept it at ``bcd0b513``
(see the refresh note below) is resolved: cast-bootstrap5 ``main`` now takes
django-cast from the ``develop`` branch, as this project does.

The update brings the search suggestion input fixes (text composition and
modified clicks are respected) with a rebuilt search modal bundle, so
``collectstatic`` picks up a new hashed asset. It has no migrations and needs no
settings change.

2026-10-12 django-cast and django-indieweb refresh
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``uv.lock`` moves django-cast ``develop`` from ``0e55a47b`` to ``95965b91`` and
django-indieweb ``develop`` from ``5187311d`` to ``289ea25a``. No other locked
package changed. cast-bootstrap5 stays at ``bcd0b513``: its ``main`` now pins
django-cast to a fixed commit in ``tool.uv.sources``, which conflicts with
tracking ``develop`` here.

* django-indieweb migration ``0029_reconcile_no_scope_grants`` deletes duplicate
  no-scope tokens and auth codes before ``0030_scope_not_null`` makes the scope
  column non-null. Take a database backup before deploying.
  The ops-control deploy migrates while the previous release is still serving
  and restarts the service afterwards. The previous pin stores a no-scope grant
  as ``NULL``, so an IndieAuth authorization issued without a scope during that
  window can recreate a duplicate and make ``0030`` fail, or fail itself once
  ``0030`` has run. Do not authorize IndieAuth clients while deploying. If
  ``0030`` fails, ``0029`` is already recorded and a plain rerun skips it:
  run ``migrate indieweb 0028`` (reversing ``0029`` is a no-op), then deploy
  again so ``0029`` reconciles the new rows before ``0030``.
* django-cast strips EXIF GPS from new image uploads. Existing originals are not
  rewritten; ``python manage.py report_image_gps`` lists them read-only.
* django-cast restricts the Wagtail images API to staff unless
  ``CAST_PUBLIC_IMAGES_API`` is ``True``. The setting stays unset here.

The 153 application tests passed on Python 3.14.7 against PostgreSQL; browser
tests were not run. ``makemigrations --check`` reported no changes.

2026-09-16 django-cast release pin
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The focused django-cast refresh advances the intentionally retained Git pin
from ``b36ddd4b`` to the released 0.2.65 commit ``1021142d``. PyPI now also
publishes 0.2.65. No other locked dependency changed. See the
`final release notes <https://github.com/ephes/django-cast/blob/0.2.65/docs/releases/0.2.65.rst>`_.
The 82 application tests and all 11 Chromium browser tests passed on Python
3.14.5. The migration graph applied to empty SQLite, and the settings,
model-change, changed-file hook, and documentation checks also completed.

2026-09-08 refresh
~~~~~~~~~~~~~~~~~~

* django-cast: 0.2.64 at ``c4a9e97a`` to unreleased 0.2.65 at ``b36ddd4b``.
  The latest published PyPI release at upgrade time remains 0.2.64.
* Django: 6.1 to 6.1.1; Wagtail remains 8.0. Both Cast theme pins are unchanged.
* django-indieweb: 0.6.1 to 0.6.2; Gunicorn: 26.0.0 to 26.2.0;
  django-debug-toolbar: 7.0.0 to 8.0.0; Playwright: 1.61.0 to 1.62.0.
* Refreshed 77 packages in total within the existing dependency constraints.
  Removed the now-unused ``setuptools`` and ``decorator`` dependencies;
  ``pkg_resources`` is no longer available in the frozen production environment.

Cast includes permission, feed-isolation, comment, and editor rich-text fixes.
Legacy audio/video collection POST endpoints now reject uploads; clients must
use the editor media API. No project application, configuration, script, or test
references to those legacy upload paths were found. A scan of the shared
production Traefik access log during the companion homepage upgrade found no
such POSTs across 27,632,499 entries; this covers observed usage, not unknown
clients outside the available history. Editor rich-text writes are normalized
against configured Wagtail features. See the
`upstream release notes <https://github.com/ephes/django-cast/blob/b36ddd4b3b3e31b73dd822b749304957c4b3ffe0/docs/releases/0.2.65.rst>`_.

The 82 application tests and all 11 Chromium browser tests passed on Python
3.14.7 using in-memory SQLite. Browser tests used ``config.settings.e2e``,
``DJANGO_ALLOW_ASYNC_UNSAFE=1``, and ``--migrations --create-db`` after installing
the matching Chromium browser. The full migration chain applied to empty SQLite,
and ``makemigrations --check --dry-run`` found no changes. Local settings checks,
including debug-toolbar 8.0, completed with existing allauth deprecation warnings.
The test settings also report a missing Vite manifest.

The new production dependencies, including the pillow-heif wheel, installed in
an isolated environment on the production Linux host with Python 3.14.7.
Against the production PostgreSQL database, that environment's migration plan
was empty and its settings check reported only the allauth deprecations. A fresh
custom-format database dump was saved and its catalog checked with
``pg_restore --list``; the previous dependency files were also retained. No
schema rollback is needed when redeploying the previous commit for this refresh.
PostgreSQL's pre-existing collation-version mismatch was resolved on 2026-09-16
by rebuilding all 114 indexes that use the database default collation
concurrently, then refreshing the database metadata from glibc 2.35 to 2.39.
The post-maintenance check found no invalid user indexes; system catalog indexes
were outside the targeted rebuild. A cluster-wide check found that the
unrelated ``lead`` and ``template1`` databases still carry the old version and
are outside this application release follow-up.

.. _sentry-privacy:

Sentry Privacy
--------------

Error reports sent to Sentry do not identify visitors or users:
``config.settings.production`` calls ``sentry_sdk.init`` with
``send_default_pii=False`` and ``max_request_body_size="never"``. Events keep
the stack trace (including local variables) and the request URL, method and
non-sensitive headers, but not client IP addresses, the logged-in user,
cookies or request bodies (form posts, JSON payloads, uploads).

These are fixed defaults, not ``.env`` settings; change them in the settings
module only after an owner decision. ``tests/test_production_sentry.py``
guards them.

Timeouts of S3 and Mailgun
--------------------------

When S3 or Mailgun does not answer, a request gives up soon. ``AWS_S3_CLIENT_CONFIG``
(``config/settings/base.py``) allows 2 seconds to connect, 10 seconds without a byte and
one retry; boto3's defaults would block a request for five minutes. The timeouts do not
limit the length of a transfer. ``ANYMAIL["REQUESTS_TIMEOUT"]``
(``config/settings/production.py``) allows 3 seconds to connect to Mailgun and 10 for its
answer. If a newsletter mail runs into that limit, its delivery is marked as failed
although Mailgun may have accepted it; look there before sending it again.

Logging
-------

A failed request (4xx, 5xx) appears with its status and its URL pattern instead of its path, e.g.
``Not Found: /newsletter/confirm/<str:token>/``: the links of the newsletter and of a password reset
carry their secret in the path. An address that no pattern knows is ``(no matching URL)``. The message
of an exception stays, but parts of the path with 16 or more characters are ``[Filtered]`` there. The
reason of a failed CSRF check is missing, because it can quote the referrer. This is
``python_podcast.core.log_format.RequestFormatter``; Sentry and the error mails do not use it. Which page
failed is in Sentry and in the :ref:`error mail <error-mails>`. In your own log calls, leave keys and addresses out.

.. _error-mails:

Error Mails
-----------

On a server error, staging and production also mail the ``ADMINS``. Production mails
everybody in the list in ``config/settings/base.py``, staging only the first
(``config/settings/staging.py``). The mail comes from
``python_podcast.core.error_mail.PrivateAdminEmailHandler``, which replaces
Django's handler in ``LOGGING``. It contains the time, method, path, host, view and
browser, and the type and traceback of the exception and its causes.

Everything else is left out: client addresses, cookies, other headers, form data,
the query string, the user, settings and local variables. In the path, values that
the URL pattern names ``username``, ``uidb36`` or ``uidb64`` (the user ID in password
reset links) or like a secret (``token``, ``key``) become ``[Filtered]``; a path that
matches no URL is not shown. The error message is missing too, because it can repeat
what somebody entered (PostgreSQL's ``Key (email)=(...) already exists``). Read it in
Sentry or, with the time from the mail, in the service's journal.

``tests/test_error_mail.py`` runs the production logging configuration with Django's
in-memory mail backend and sends nothing.

.. _hsts:

HSTS
----

Two layers send ``Strict-Transport-Security``:

* Traefik, through the ``wagtail_deploy`` headers middleware in ops-library:
  ``stsSeconds: 15552000`` (180 days), ``stsIncludeSubdomains`` and
  ``stsPreload``. This is the header visitors see while that middleware is in
  place.
* Django's ``SecurityMiddleware`` (``config.settings.production``), as the
  fallback when the site is served without that middleware.

Django defaults to the same 180 days with ``includeSubDomains`` and **without**
``preload``. The old cookiecutter value (``max-age=60`` plus ``preload``) is
gone. ``preload`` asks browsers to hard-code the domain and its subdomains as
HTTPS-only; removal from the preload list takes months, and hstspreload.org
requires ``max-age`` of at least one year anyway, so the token does nothing
useful at 180 days. ``manage.py check --deploy`` reports ``security.W021``
for this on purpose.

The settings can be overridden from ``.env``:

* ``DJANGO_SECURE_HSTS_SECONDS`` (default ``15552000``)
* ``DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS`` (default ``True``)
* ``DJANGO_SECURE_HSTS_PRELOAD`` (default ``False``)

Upgrade path to preload (owner decision): confirm every subdomain of the domain
serves HTTPS, set ``DJANGO_SECURE_HSTS_SECONDS=31536000`` and
``DJANGO_SECURE_HSTS_PRELOAD=True``, raise ``stsSeconds`` in the Traefik
middleware to match, then submit the domain at https://hstspreload.org/.
Until then the ``stsPreload`` flag in the Traefik middleware should be dropped
in ops-library so both layers agree.

2026-10-09 database connection recovery
----------------------------------------

Production and staging enable ``CONN_HEALTH_CHECKS`` on the default database.
Django checks persistent connections before reuse during a request and replaces
connections closed by a PostgreSQL restart. The existing 60-second
``CONN_MAX_AGE`` remains unchanged. Requests made while PostgreSQL is unavailable
can still fail; this setting does not retry interrupted transactions.

The verified recovery path is persistent connection reuse by web requests;
this is not a retry mechanism for interrupted transcript tasks. The transcript
worker retains systemd's automatic restart on unexpected database connection
failures. For planned PostgreSQL maintenance, pause task producers, drain both
``READY`` and ``RUNNING`` tasks, and gracefully stop active database task workers.
Verify clean shutdown and re-check queue state before restarting PostgreSQL;
restore workers and producers after database readiness. The current worker stop
timeout is 90 seconds, so a long task must finish before maintenance. PostgreSQL
is shared with other applications; coordinate their workers and maintenance
window too.
The operator procedure and staging verification are recorded in ops-control's
``runbooks/python-podcast-database-maintenance.md``.

Conversion Service
------------------

Mediahelm, a separate service, can make the image sizes and convert the videos, so that this host does not compute them
("Converting on Another Machine" in the documentation of django-cast). It is on only if both variables are set:

* ``CAST_MEDIAHELM_API_BASE``: the address of the service
* ``CAST_MEDIAHELM_API_KEY``: the key of this site. Production, staging and every copy need a key of their own. With the
  same key, a copy of the database would fetch and delete the jobs of the original.

ops-control always writes both and leaves them empty until ``python_podcast_mediahelm_enabled`` is ``true`` for the host. Empty or
missing, the site makes image sizes itself, and videos stay as they were uploaded. ``manage.py check`` names what is wrong
with the values. The database worker (``python-podcast-db-worker``, "Transcript Worker" below) sends and fetches the files; no other queue
or worker is needed. No page waits for the service.

* **Turn it on** after the version that reads the variables has been deployed, web process and worker together.
* **While the service cannot be reached**, uploads and publishing work, and jobs wait. Visitors see the original, or a
  preview or grey area for an HEIC, and the uploaded video. The worker logs ``Images and videos wait for the service``.
* **Videos that exist already** are converted only after ``manage.py convert_videos``. Do not run it on
  staging: it takes all old videos, the nightly copy of the production database forgets the converted versions, and their
  files stay in the media bucket, which production uses, too.
* **Turn it off** with the switch and a deploy. Sizes that are missing then are made by the worker of the site after the
  first view of a page.
* **This version needs migrations** ``cast.0113`` **and** ``cast.0114``: without their columns every page of a blog answers with
  an error 500. As long as production is on an earlier version, that also concerns the nightly copy of its database on staging.
  ops-control migrates the copy before the site starts (second ``ExecStart`` of ``python-podcast-restore-scrub.service``).
* **Back to a version before this one** (django-cast ``c015611e``): deploy it and leave the database as it is. It runs with both
  migrations, stores and deletes media, shows the uploaded videos again and makes missing sizes itself. Its worker
  marks tasks named ``cast.conversion.look_after_jobs`` as failed, which does no harm. Do **not** run ``migrate cast 0112``
  while this version serves the site. If the tables have to go, too, stop the site and its worker first, migrate with this
  version, then deploy the earlier one. That deletes the list of open jobs.

Transcript Worker
-----------------

Voxhelm transcript generation from Wagtail admin queues completion work on the
``cast_transcripts`` Django Tasks database backend. The ops-control
``deploy-python-podcast.yml`` playbook enables a managed systemd worker in
addition to Gunicorn::

    uv run python manage.py db_worker --backend cast_transcripts --worker-id python-podcast-transcripts

The worker service uses the ``cast_transcripts`` backend alias and the stable
``python-podcast-transcripts`` worker id. The worker requires the
``django_tasks_db`` migrations to have been applied before it starts processing
jobs. Full-episode Voxhelm diarization can exceed django-cast's default polling
window, so this project sets ``CAST_VOXHELM_POLL_TIMEOUT`` to six hours by
default.

Public transcript artifacts
---------------------------

Published transcript artifacts (Podlove/WebVTT/DOTe) are public for this
podcast: podcast feeds link to transcript endpoints and the transcript text is
intended to be available to listeners. django-cast reads and writes these public
artifacts through the ``cast_public_transcripts`` storage alias, which this
project points at the same public S3 media storage as ``default``. This lets
django-cast read the existing ``cast_transcript/`` S3 objects by their stored
names while the public transcript HTML, player cues, PodcastIndex JSON, and
WebVTT remain served through Django.

Private known-speaker suggestion sidecars and contributor voice references are a
separate concern and use the ``cast_voice_references`` filesystem storage under
``private_media/``. ``cast_private_media`` is not used as the public transcript
workaround anymore.

Voxhelm credentials should be supplied through deployment-managed environment
variables rather than relying on the Wagtail database token field. Configure
``CAST_VOXHELM_API_BASE`` and ``CAST_VOXHELM_API_KEY`` in the shared
environment used by both Gunicorn and the transcript worker, and leave both
the API base and the token field of the Wagtail ``Voxhelm settings`` blank.
django-cast takes the two values as a pair from one level: a site with only
one of the two Wagtail fields filled does not inherit the other from the
environment, and transcript generation is disabled for it.

Known-speaker recognition
-------------------------

Anonymous diarization clusters voices but cannot reliably recover a known
recurring speaker on this podcast's mono live-room recordings. To use
contributor voice references for known-speaker recognition:

* Enable diarization (``CAST_VOXHELM_DIARIZATION_ENABLED=true`` or the
  site-level Voxhelm setting).
* Enable known-speaker recognition with ``CAST_VOXHELM_KNOWN_SPEAKER_ENABLED=true``
  (or the site-level Voxhelm setting) in the shared environment used by both
  Gunicorn and the transcript worker.
* Ensure Voxhelm's ``VOXHELM_ALLOWED_URL_HOSTS`` includes the host that serves
  reference audio. References are sent as source ranges into already-uploaded
  mastered audio (the CloudFront media host), so that host must be allowlisted
  on the Voxhelm side.
* Configure the Voxhelm known-speaker backend: ``VOXHELM_DIARIZATION_BACKEND=pyannote``
  with a Hugging Face token (``VOXHELM_HUGGINGFACE_TOKEN``) that has accepted the
  ``pyannote/wespeaker-voxceleb-resnet34-LM`` model terms.

When enabled, diarized transcript jobs send the approved voice references of an
episode's expected contributors to Voxhelm. Voxhelm returns per-segment speaker
suggestions (candidates, confidence, margin, uncertainty, raw diarization
labels) which django-cast stores privately on the transcript. Known-speaker
results are suggestions: public transcript output stays unlabeled until an
editor reviews and approves them.

Applying the django-cast version with these features runs one new migration
(``cast.0071``) adding the private known-speaker suggestion field and the
site-level known-speaker setting. Bump the pinned ``django-cast`` commit, run
``uv lock --upgrade-package django-cast``, apply migrations, and redeploy.

Receiving webmentions
---------------------

Only two django-indieweb views are routed,
both without authentication:

* ``/indieweb/webmention/`` accepts ``POST`` (submit a mention; the same page as
  source and target gets ``400``), ``GET`` and
  ``HEAD`` (a plain-text discovery response with the ``Link`` header) and
  ``OPTIONS`` (CORS preflight). Other methods get ``405``.
* ``/indieweb/webmention/<status_token>/`` accepts ``GET``, ``HEAD`` and
  ``OPTIONS``. GET and HEAD use the status polling rate limit described below.
  A status token is an unguessable random value known only from the
  ``Location`` header of the submission.

IndieAuth, authorization metadata, token issuance,
introspection, token management/revocation, Micropub, media and WebSub callbacks
remain unrouted (404). The status URL returns verification state and, when
available, its timestamp; it does not disclose submitted URLs or content.

Live, public cast blog, post and episode pages advertise the endpoint through
an HTTP ``Link: <…/indieweb/webmention/>; rel="webmention"`` header, across all
themes. The middleware preserves existing Link values in order and appends
the discovery link when the page has no Webmention relation for that endpoint.
It resolves relative Link targets and ``anchor`` parameters against the request
URI for this comparison. A link anchored to another page or fragment is
preserved alongside the page's discovery link. Newly added discovery links use
an absolute endpoint URI. The scan stops at the first match. If the existing
Link header exceeds 8,192 characters, the middleware leaves it as supplied to
avoid adding a potentially duplicate advertisement. See `RFC 8288 <https://www.rfc-editor.org/rfc/rfc8288.html#section-3>`_.

Discovery reads page metadata from mapping template contexts. Custom template
responses with other context types keep their supplied Link headers as they
render.

Drafts, previews, restricted pages (including ancestor restrictions),
account/admin pages and error responses do not advertise it. The receiver
accepts HTTP(S) targets on the current Django Sites domain; discovery is limited
to public cast content. No custom target resolver or comment adapter is enabled.

A submission stores a ``pending`` Webmention, enqueues
``python_podcast.core.webmention_tasks.process_webmention`` on the
``cast_transcripts`` Django Tasks database backend and returns ``202 Accepted``
with its status URL in ``Location``. The request does not fetch remote pages.
The existing ``python-podcast-db-worker`` verifies the source backlink and
stores parsed data. It shares its queue with images and transcripts; a running
transcription does not occupy it. With no worker, mentions stay pending. Locally,
run ``uv run python manage.py db_worker --backend cast_transcripts``; test
settings use ImmediateBackend and intentionally execute tasks immediately.

The synthetic integration tests run the public bounded ``db_worker`` command
(``--batch --max-tasks 10 --no-startup-delay --no-reload``). They verify backend
and queue selection, the claim and terminal task states, failed-source and
failed-task isolation, and execution exactly once. Discovery tests render real
inherited login/group restrictions as an authorized reader: even a successful
private response has no discovery header or mention content. Run both with the
dependency migrations against a disposable PostgreSQL database::

    uv run --locked pytest --create-db --migrations -p no:sugar tests/test_webmention_queue.py tests/test_webmention_discovery.py

A missing backlink or failed fetch marks the mention ``failed``. A failed task
appears under Tasks Database Backend in Django admin, can leave the mention
``pending``, and is not retried automatically. Re-submitting the source/target
pair queues it again.

A mention set to ``spam`` in the Django admin stays spam whatever a later
submission or check finds. To accept it again, set another status in the admin.

``INDIEWEB_RATE_LIMITS`` permits 60 receiving requests per client address and
HTTP method in a fixed 300-second window; excess requests get ``429`` with
``Retry-After`` and enqueue nothing. Production's existing
``INDIEWEB_RATE_LIMIT_TRUSTED_PROXY_HOPS`` selects the address appended by
Traefik. Counters use the shared default file cache: increments are not atomic
and cache eviction can reset them early. A cache write failure rejects requests.

Status polling at ``/indieweb/webmention/<status_token>/`` uses the
``webmention_status`` limit: 120 requests per client address and HTTP method
(GET and HEAD separately) per 300 seconds; excess requests get ``429`` with
``Retry-After``. The same shared file cache and counter caveats described
above apply to status polling.

Owner inspection and publication
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Received mentions are visible to authorized staff in Django admin under
**Indieweb → Webmentions**, with source/target, author, content and status.
The library stores ``pending``, ``verified``, ``failed`` and ``spam``: these
are processing states, not owner approval. Homepage renders verified mentions
using its template tags; it has no separate approval status. Python Podcast
renders none of them on public pages, including verified mentions, and does
not convert them into public comments. Owner inspection is required before
any future publication workflow; changing status in admin does not publish.

No project migration is needed: ``indieweb`` is already installed and its
packaged migrations own these tables. Normal deployment must run ``uv run
python manage.py migrate`` before starting web/worker processes; verify with
``uv run python manage.py showmigrations indieweb``. CI additionally runs the
Webmention tests with real migrations and checks their applied history and
Webmention table, since the regular suite uses ``--no-migrations``.

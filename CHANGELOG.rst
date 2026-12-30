Changelog
=========

Unreleased
----------

* Relocks django-cast to ``d2da579f``, which changes nothing on this site yet: "Post photos", which stays off
  (``CAST_POST_PHOTOS``), keeps a click in Safari while photos are still uploading, and a process scales only one photo
  at a time, as the database worker already does. No migration.
* The filter by month begins with the newest month again in the Web Components theme. In the Bootstrap 5 theme it does so
  too in the search window when that was opened on a list of a single month. Relocks cast-webcomponents to ``b5476db3``
  and cast-bootstrap5 to ``8db43bf8``. No migration.
* A separate service can make the image sizes and convert videos, so that the web server does not compute them. It is off
  until ``CAST_MEDIAHELM_API_BASE`` and ``CAST_MEDIAHELM_API_KEY`` are set (``docs/deploy.rst``, "Conversion Service");
  without them nothing changes. If the recording of an episode is replaced, the CMS asks whether its transcript and
  chapter marks still fit; until somebody decides, they stay public. Relocks django-cast to ``001b0e0f``. Migrations
  ``cast.0113`` (a table for the jobs, two unused columns go) and ``cast.0114`` (two empty columns).
* Pictures whose size is listed in the database without a file are made again in the background. A transcript that was
  made elsewhere is stored only for the recording it was made from. Fixes of the page "Post photos", which stays off
  (``CAST_POST_PHOTOS``). Relocks django-cast to ``c015611e``. Migration ``cast.0112`` adds an empty column.
* Takes the latest fixes of django-cast: an image size that is listed in the database without a file no longer leads to
  an error 500. The page "Post photos" of the CMS stays off (``CAST_POST_PHOTOS``). Relocks django-cast to
  ``c8c78b98``. Migration ``cast.0111`` adds an empty table.
* Fixes of django-cast and the five themes. A comment that is being written survives a look at another page, and the
  page goes on from a comment that was just sent. The title in the player bar leads back to the player on the page of
  the episode without loading it again. Embedded videos keep their shape. The player fits phones that are 360 to 392
  pixels wide.
* Covers in lists and players are small WebP pictures instead of the originals. The first view of a page creates the
  sizes that are missing.
* The place a photo was taken at is also removed from XMP data and from the second picture of an HDR photo. Editors can
  upload photos as iPhones store them (HEIC).
* Feeds name documents and other links of the site with their full address, and list an episode and its alias once. No
  GUID changes.
* Relocks django-cast to ``d170b084``, django-indieweb to ``b50f2334``, cast-bootstrap5 to ``ec183350``, cast-react to
  ``d2495bf9``, cast-svelte to ``78306dd5``, cast-vue to ``dfb4539b`` and cast-webcomponents to ``a1d48e50``.
  Migrations ``cast.0108`` to ``cast.0110``: help texts, an empty column and an empty table. The conversion of videos
  and the upload of audio to Voxhelm stay off.
* Choosing a theme works from the preview of another one, too: the address to come back to no longer contains
  ``?theme=``, which won over the choice. Page and filters stay. No migration.
* Switching off the pages from memory (``DJANGO_GUESTCACHE=False``) no longer breaks the forms of pages that visitors
  have open. Guests can still choose a theme, and a comment form can be sent for a day (``docs/guest_pages.rst``).
  No migration.
* ``docs/deploy.rst`` says how to go back to a version whose worker does not know the image sizes of drafts.
* The bar of the player stays in place when chapters or transcript open: the panel now opens above the bar, and only its
  lines scroll. Long transcripts scroll smoothly in Safari and no longer jump back to the current line while you scroll.
  The buttons for the previous and next match are disabled without matches. Relocks django-cast to ``e4180f3c``.
  No migration.
* The players tell a broken connection from the end of a recording: they say so, keep the position and go on from there.
  Safari reports both as the end. The React player goes on with the next audio format when a file is missing.
  Lists of posts have a page title in the Bootstrap 4 and plain themes, and the confirmation before an audio is deleted
  also names the posts whose unpublished changes use it. Relocks django-cast to ``6546bb1e``, cast-react to ``68872abf``,
  cast-vue to ``6b7a0947`` and cast-webcomponents to ``9b8879d5``. No migration.
* Episodes in the pp theme are no longer wider than a phone. Long links in comments and show notes break, and images and
  embedded videos shrink to the screen. No migration.
* Highlighted code in the Bootstrap 5 theme has a contrast of at least 4.5:1. Relocks cast-bootstrap5 to ``b5713dd0``.
  No migration.
* Fixes of django-cast and the themes: the players go on with the next audio format when a file is missing or
  damaged, and say so when none plays. Very long words and names no longer make pages wider than a phone. An image
  without renditions and a media storage that does not answer no longer lead to an error 500. A refused comment is
  explained next to the form. An empty list in the Bootstrap 5 theme says so. Wagtail offers the permissions for
  audio, video and transcripts per group; nobody gets access by the update. Relocks django-cast to ``66c36137``,
  django-indieweb to ``66a579d4``, cast-bootstrap5 to ``4b813727``, cast-vue to ``b47e225b``, cast-react to
  ``521d4ca5``, cast-svelte to ``159f83b8`` and cast-webcomponents to ``09bc058e``. No migration.
* Error mails of staging go only to the first of the ``ADMINS``; production is unchanged. No migration.
* Bootstrap 5 theme, after following a link within the site: comments can be answered again and no longer reload the
  page, which stopped the player; the search button appears on lists and only there; copying the link and the gallery
  work. In this and the pp theme, choosing a theme stays on the page instead of going back to the one opened first
  (``docs/enhanced_navigation.rst``). No migration.
* The pp theme loads the script of the comments, so that "antworten" works. Its filters, its pagination and its
  theme menu are in German, and a search without results says so.
* Show notes: a new link no longer brings an empty extra link that kept the page from being published. The text
  before a link is set apart from it. The names and hints in the editor and the coupon code are in German. No migration.
* The login page offers an account only while registration is open, names the forgotten password once, and is in German
  like the page to reset the password. The headings of the account pages fit on a phone.
* The images of a post's galleries are kept at the post (``Post.gallery_images``) instead of in a table of their own.
  Pages look the same. Relocks django-cast on develop with migration ``cast.0106``, which copies the images. To go back,
  run ``manage.py migrate cast 0105`` with the new code first.
* Fixes of django-cast: paging in the audio and video choosers, a question before unsaved choices in the transcript
  editor are lost, blank lines between chapter marks, feeds that link only transcripts that exist and give links in
  descriptions a complete address, and filters by tags with umlauts. Episode covers that cannot be made no longer
  break the overview of the Svelte and Web Components themes. Relocks django-cast from ``6efc7edb`` to ``50a9fcaf``,
  cast-svelte to ``3dd8c54a``, cast-webcomponents to ``7f66d6ae`` and cast-vue to ``5c811161``. Migration
  ``cast.0107`` adds one empty column.
* The list of episodes no longer fails when the media storage does not answer while the small picture of a play card is
  still missing. The card then shows the picture of the player.
* Updated dependencies. No migration.
* Remove the storage alias ``backup`` (``backups/media``). Only django-cast's commands ``media_backup``
  and ``media_restore`` copied files there, and django-cast removed them; the media files are backed up
  every night with rclone. Needs a django-cast without these commands, because older versions of
  ``media_stale`` and ``media_replace`` ask for the alias. No migration.
* The local development styleguide always shows django-cast's own demo media. django-cast no longer
  downloads pictures, audio and transcripts from this site and wersdoerfer.de for it; the settings
  for that are gone from ``config/settings/local.py``. Only local development is affected.
* The list of episodes no longer fails when the media storage does not answer while the picture of its link preview
  is still missing. The preview then has no picture for a while.
* Browsers keep the scripts, styles and fonts of the themes and the player that Vite names with a checksum for good
  instead of 60 seconds (``docs/documents.rst``).
* A document stored with a file extension that is no longer allowed keeps its title, tags and collection editable. A
  file that waits in the bulk upload is checked again before it becomes a document.
* A Webmention from a page to itself is refused. Relocks django-indieweb from ``7d5e999`` to ``849e57c``. No migration.
* Phones get the cover of a post, the picture its text begins with and the posters of videos small and from
  this site instead of CloudFront (``/page-pictures/``), in the React, Vue, Svelte and Web Components themes. One
  poster was a photo of 3 MB. Videos have their size in the page, so that the text no longer moves. Relocks
  django-cast on develop for ``cast.page_pictures``. No migration and no change of the default theme.
* The Bootstrap 5 theme keeps long headings of the feed, newsletter and error pages within a phone's screen, and the
  arrow keys no longer load pictures while the gallery is closed. Relocks cast-bootstrap5 from ``1348a87`` to
  ``83fa8d3``. No migration.
* The four themes and django-cast bring fixes from a review: the filter menus of the React theme work in Safari, the
  slider and the chapters of the Web Components theme do too, the picture view of the Vue theme no longer cuts off
  pictures on a wide screen, and in the Svelte theme a link to a moment works while another episode plays. A cover
  whose file is broken no longer stops a page. Embedded pages without a title get one. The page with the feeds names only formats that have episodes.
  No migration.
* ``switch-to-git-sources`` takes the Git sources from the committed ``pyproject.toml``. It had pins of its own
  that were too old for this site.
* The imprint has a description, headings without a skipped level, and names the address of the
  dispute platform without ``https://``.
* The links to the about page, imprint and privacy keep the theme of a preview (``?theme=vue``), so an episode
  plays on there too.
* The ``plain`` theme links the about page, the imprint and the privacy page on every page.
* The React theme gives headings, picture links and embedded frames in old posts proper levels and names for
  screen readers.

* Imprint, privacy and the about page are linked in the footer of every page in the Vue, React and Svelte
  themes too. Their redesigns had left no way there.

* The preview of a draft with many new images opens at once. The worker creates the image sizes in the
  background as soon as the draft is saved, and the open preview shows each image when it is ready.
  An image whose file cannot be read is marked. Relocks django-cast on develop from ``ae59a3fc`` to
  ``9b453a27``. No migration.

* Offer the Web Components theme (cast-webcomponents, from a Git commit; not on PyPI) in the theme menu as
  "Web Components". Django renders its pages, there is no build step, and the player keeps running
  between pages. Its templates for this site are in ``templates/cast/webcomponents/``. No migration
  and no change of the default theme.

* Give the privacy page a description, and it and the about page headings without a skipped level.

* New theme "Svelte" (cast-svelte), selectable next to the others, also for the flat pages.
  The default theme stays the same. No migration.

* The React theme has a new design, and its pages arrive complete from the server: episodes,
  chapters, search, filters and comments are in the HTML and can be read without JavaScript.
  Pins cast-react to the redesign commit.

* The Vue theme has a new design, and its pages arrive complete from the server: episodes,
  chapters, search, filters and comments are in the HTML and work without JavaScript.
  Pins cast-vue to the redesign commit. ``/favicon.ico`` answers with the icon instead of 404.

* The newsletter subscribers are under "Newsletter" in the menu of the editor; the longer
  entry was cut off. A new episode that goes live on schedule shows the scheduled date
  instead of the date of its draft. Relocks django-cast from ``b23122dd`` to ``ae59a3fc``.
  Migration ``cast.0105`` adds one empty column and changes no dates.

* The bar of the player fits on phones from a width of 320 pixels on, also in episodes of
  more than two hours; before, two buttons were cut off. Only the narrowest phones do
  without the button for the keyboard shortcuts.

* The keys in the player's keyboard shortcuts are readable; they were light on light, or
  dark on dark (django-cast ``59a4c3e5``). No migration.

* The log shows the URL pattern of a failed request instead of its path, so the secret part
  of newsletter and password reset links no longer gets into the journal
  (``docs/deploy.rst``, "Logging").

* Update sqlparse to 0.6.1 (CVE-2026-112307).

* PageSpeed: public pages no longer violate the report-only Content-Security-Policy. The
  scripts of the show page, the episodes and the subscribe page are static files; the
  script that sets the color mode early is allowed by its hash (``docs/csp.rst``).
  Links in the newsletter form are underlined, videos load only when they are played
  (django-cast ``b23122dd``, cast-bootstrap5 ``1348a878``). No migration.

* The player speaks German: play cards, dock, transcript with its search, chapters, share
  dialog, messages and screen reader texts. The texts of the player come from django-cast's
  catalog (django-cast ``00c5075d``), those of the card and the dock are part of this site.
  No migration.

* Relock django-cast to ``fef9b2ee``. Finished feeds no longer pile up in the default
  cache, where nobody read them since the pages for guests come from memory. Field
  names, help texts and messages in the editor are in German; the windows to choose
  audio, video and transcripts have their tabs back. The public pages and feeds stay the
  same. Migration ``cast.0104`` changes labels only, no table.

* On the servers, the four web processes share the memory of the loaded site, and during
  a restart visitors wait for a few seconds instead of getting an error
  (``docs/deploy.rst``, "Server Processes").

* Publishing an episode with many photos answers at once. The task worker creates the image
  sizes afterwards; until then the page shows the original photos. A running
  transcription no longer holds up mails and images on the same worker, and it goes on
  after a restart (django-cast ``8246f84a``). No database migration is needed.

* If S3 or Mailgun does not answer, a request gives up after seconds instead of minutes
  (``docs/deploy.rst``, "Timeouts of S3 and Mailgun").

* Visitors who are not logged in get finished pages and feeds from memory
  (``wagtail-guestcache``, ``docs/guest_pages.rst``). Every change of the content, also a
  comment, is visible with the next request. The link from an episode back to the list
  now leads to its first page. ``migrate`` creates triggers in the database; the
  previous version runs with them. ``DJANGO_GUESTCACHE=False`` and a restart switch it
  off.

* Episodes and posts go online at their "Go live" time and offline at their expiry
  time, within about five minutes; so far nothing ran Wagtail's ``publish_scheduled``.
  ops-control installs the timer with the site's deploy (``docs/deploy.rst``,
  "Scheduled Publishing").

* Relock django-cast to ``0c4eb56c``. Show pages and feeds need fewer database queries and
  less computing time. Images in lists and feeds carry their description as alternative
  text, as on the page of the episode; before, it was missing there. Everything else
  stays the same. The player cards on overviews load the renditions of all covers with
  one query instead of five (``docs/enhanced_navigation.rst``). A setting that
  django-cast no longer reads is gone. No migration.

* The site prepares its database queries, so PostgreSQL can keep their plans,
  and a request is no longer wrapped in a transaction (``ATOMIC_REQUESTS``):
  code that needs one opens it itself. On staging, pages took 10 to 14 percent less
  time (``docs/deploy.rst``, "Database Connections"). No migration.

* Relock django-cast to ``85a6b035``. Episodes and shows may have umlauts and other
  Unicode letters in their address; before, one such episode made its page and every
  feed a server error. The pages of a show with such an address now name its feeds as
  well. Existing addresses stay the same. The editor says at the visible date that it
  does not delay publication. Migration ``cast.0103`` adds the empty column
  ``Episode.external_guid`` for episodes moved from another host; the feeds stay as
  they were and the previous version runs with the column.

* Relock django-cast to ``2114a898``. A page of the type "Home page"
  (``cast.HomePage``) no longer answers with a server error, neither on the site nor
  in the editor's preview, and one with a gallery opens in the editor again. This
  site has no such page yet. No migration.

* Deploys no longer rebuild the search index; a daily timer does. Saved pages are
  still found at once. After an update of django-cast or Wagtail whose release notes
  ask for ``update_index``, start ``python-podcast-search-index.service`` once on
  each host (``docs/deploy.rst``, "Search Index").

* Relock django-cast to ``0f93fcb2``. Transcript pages and the transcript files for
  players and podcast apps answer faster: a request reads only the file it shows from
  the media bucket, instead of all transcript files several times. Which speaker names
  are public does not change. No migration.

* Relock django-cast to ``f575221d``. The podcast feeds offer the transparent
  original of the show's cover as ``podcast:image`` with ``purpose="artwork"``, so
  that apps such as Delve show it on their own light or dark background.
  ``itunes:image`` and ``<image><url>`` stay the JPEG that Apple Podcasts requires.
  Migration ``cast.0101`` adds a column, and ``cast.0102`` stores a copy of
  existing transparent artwork in the media bucket. The previous version runs on
  the new schema, but it cannot create iTunes artwork there. If it replaced the
  image of existing artwork, save that artwork once more after upgrading again;
  otherwise the feeds keep the transparent copy of the former image.

* Error mails to the admins no longer contain the client address, cookies, headers
  with credentials, form data, the query string or the user. They still name the
  time, page, view, browser and the type and traceback of the error; the error
  message itself is in Sentry and in the server log (``docs/deploy.rst``, "Error
  Mails"). The recipients stay the same. No migration.

* Relock django-cast to ``47a0b010``. Quotes and lists sent to the editor API as
  Markdown keep their form; ``> Text`` was stored as an empty quote and an ordinary
  paragraph. Stored posts are not changed. No migration.

* Relock django-cast to ``1ac189dc``. A client that changes a post or episode
  through the editor API no longer removes pictures, iframes, tables, anchors or
  the quote around a paragraph. The API shows such a paragraph as a placeholder
  that keeps it unchanged; edit it in the CMS. A new ``<img>`` in a text is refused
  with an error. Stored posts are not changed. No migration.

* Relock django-cast to ``72097853``. The newsletter can mail the whole post
  instead of a short text (setting *Content of the mail*; the short text stays the
  default), stores the wording of the signup as proof of consent and asks a
  voluntary "Warum hast du dich angemeldet?" after the confirmation. The newsletter
  stays off. Migration ``cast.0100`` adds four columns and changes no rows.

* Relock django-cast to ``7efb967b``. After a contributor is renamed, transcripts
  of old episodes show the new name instead of none. No migration; run
  ``manage.py assign_transcript_speakers`` once for existing transcripts.

* Relock django-cast to ``4c74bafa``. When the file of an audio is replaced,
  approved voice samples that are a time range of it need a new approval before
  they are used for speaker recognition again. No migration.

* Relock django-cast to ``b8768ec5``. Users who may choose audio, video or
  transcripts but not add any can open the chooser again; it failed with a server
  error. The upload tab is left out for them. No migration.

* Relock django-cast to ``c5bda186``. A speaker name whose decision is taken back
  in *Passages to check* leaves the published transcript: the files for podcast
  apps, the transcript page and the player. Deleting a user account keeps the
  audio and video it uploaded, with their transcripts and chapters; they were
  deleted with it. Migration ``cast.0099`` lets audio and video exist without a
  user; it changes no rows.

* Relock django-indieweb to ``7d5e999``: a Webmention set to spam in the Django
  admin stays spam when its source sends it again; before, it became verified
  once more. Names and text from pages that state their encoding only in the
  HTML (ISO-8859-1, Windows-1252) keep their umlauts; mentions already stored
  are not changed. The other changes concern Micropub and sending Webmentions,
  which this site does not use, an oversized fetch timeout setting, which this
  site does not set, and a restructuring inside django-indieweb. No migration.

* Going back from an episode to page 2 (or later) of the episode list shows that
  list page again and playback continues. Before, only the address changed: the
  episode stayed on screen and a playing episode stopped.

* Relock django-cast to ``2d6cd96f`` and cast-bootstrap5 to ``57bd1ec``. After
  paging, Back or a browser restart no longer shows the list without header and
  styles. In the Bootstrap 5 theme a comment can be sent after the page has been
  open for more than two hours, and Back shows the right page after switching
  from cast-vue or cast-react. Paging in a tab from before a switch to
  cast-react opens the list in that theme. No migration.

* Relock django-cast to ``3134014e``. Feeds no longer join the words before and
  after a line break, and code blocks keep their lines. The rest is a
  restructuring inside django-cast; pages, transcripts and the API stay the
  same. No migration.

* Going back to a page after following a jump link on it ("Skip to content",
  links within the show notes) shows that page again. Before, only the address
  changed and the content of the later page stayed. Playback continues.

* The filter form of the ``pp`` theme keeps the chosen dates and the ordering,
  so filtering again with another search term no longer drops them.

* Relock django-cast to ``a01faab0``: an invisible control character in one
  episode no longer breaks the whole feed. "Generate again" really transcribes
  again instead of returning the old text. Changes to a draft through the
  editor API reach the transcript workflow (glossary, guest name), and values
  that are too long are answered with the name of the field. Audio files with
  two chapters at the same start time can be uploaded. No migration.

* Relock cast-bootstrap5 to ``69e65dd`` and django-cast to ``744f42cc``. A
  search without results keeps the chosen month, category and tag for the next
  search. In the Bootstrap 5 theme the picture gallery opens again after paging
  and Back. No migration. cast-vue and cast-react stay at ``v0.0.30`` and
  ``v0.0.13``.

* Relock django-indieweb to ``d5f9ddc``: Webmentions whose target was sent in
  another spelling of the episode address (umlauts, a fragment, without the
  trailing slash) now appear and count, including those already stored.
  Mentions with very long author data are kept, and outgoing requests try
  another address of a host that is not reachable at the first one. The
  migration ``indieweb.0034`` widens a column of the IndieAuth table, which
  this site does not use; a rollback needs no database step.

* Relock django-cast to ``813306ec``: after the file of an image is replaced in
  the Wagtail admin, episodes that use it show the new image by themselves.
  The existing database worker creates its sizes
  (``CAST_RENDITION_TASK_BACKEND``), so saving does not wait for them; before,
  the image stayed empty until ``sync_renditions`` ran or the episode was
  published again. No migration.

* ``podcast_feed_check`` no longer reports the item authors as empty. Since
  the relock to django-cast ``421ce264`` the feed uses the podcast's author
  for them; an empty podcast author is still reported.

* Relock docutils to 0.23.2: 0.23.1 closes a TeX injection through image URIs
  (CVE-2026-144963) and XSS through image alt texts (CVE-2026-144966). Only
  the documentation and packaging tools of the ``dev`` group use it; the site
  does not install it. A uv override lifts the older upper bound of Sphinx
  and sphinx-rtd-theme. No other package changes and no deploy is needed.

* ``convert_show_notes --publish`` no longer makes withdrawn, scheduled or
  never published episodes public. They only get the converted draft, and the
  report names them.

* ``convert_show_notes --publish`` reports a conflict for an unpublished edit
  in a ``detail`` section that is not converted yet, instead of putting the
  edit live with the conversion. Nothing is written for such an episode.

* Links in Wagtail's emails (admin password reset, workflow and comment
  notifications) lead to the admin again. They started with ``cms/`` instead
  of the site's address because ``WAGTAILADMIN_BASE_URL`` held the admin path.
  The path is now ``CMS_URL``, and staging links to staging.

* Relock django-cast to ``b8170ee0``: drafts of an episode survive a deleted
  contributor or link, removing a link that is in use shows a message instead
  of HTTP 500, a GIF image no longer breaks its page and feed, the editor API
  keeps the gallery layout, and the audio search finds tags and subtitles. No
  migration; the deploy rebuilds the search index.

* Relock django-cast to ``abf84bf6``: while the missing image sizes of an
  episode are created, each original is loaded from S3 once instead of once
  per size. No migration.

* Update cast-bootstrap5 to ``3f19527e`` to keep long episode titles,
  comments and embedded videos within the page on narrow screens.
  Use the theme's own ``noindex`` tag on episode transcripts to avoid
  sending the directive twice.

* Relock django-cast to ``b55e2c98`` so the podcast pipeline can create
  missing guests through the editor API before crediting them in a draft.

* Relock django-cast to ``580c9c95`` so the diarization check no longer
  blocks the MP3 upload. Use per-user file locks on production and staging
  to allow immediate retries after interrupted audio or video processing.

* Add ``just smoke staging|production``: it checks the deployed public pages
  under the site names. ``docs/deploy.rst`` lists SSH host and site name per
  host; probes with old or SSH names ended as ``DisallowedHost`` errors in
  Sentry.

* Shownote conversion preserves list items with HTML attributes, including
  fragment targets, and groups containing such items or numbered sub-lists.
  Eligible neighbouring items still convert in order.

* Relock django-cast to develop ``3a59ca70`` (from ``421ce264``): social
  previews and newsletter teasers fall back to the overview text when the
  search description is only whitespace, and line breaks and list items
  separate words in the teaser. The relock also brings the develop commits
  since ``421ce264``: ``cast.0098`` (help text only), the media backup,
  restore, sizes and stale command options, feed check guidance in the
  episode editor, chapter links and images in chapter feeds, localized player
  and gallery texts and ``sync_renditions`` keeping shared files.

* ``podcast_feed_check --verify-enclosure-sizes`` compares cached feed lengths
  with storage metadata and reports stale lengths and missing audio objects.

* ``podcast_feed_check --deep-artwork`` decodes podcast cover pixels to detect
  damaged images before publication. It requires a single-frame cover.
  The default check reads the header.

* Select a public, live show with ``podcast_feed_check --podcast-id ID``.
  An ambiguous ``--podcast SLUG`` now reports the matching page IDs before checking or repairing media.

* Stage shownote archive conversions with ``--limit``, ``--after-id`` and
  ``--through-id``. The continuation keeps the original upper ID and conversion
  mode. Completed stages list conflict and error IDs for targeted recovery.

* Select episodes by page ID with repeatable ``convert_show_notes --episode-id``.
  Ambiguous slugs now show a dry-run command using a candidate ID.

* ``just logs`` reads only the requested tail of ``logs/dev.log`` instead of
  the whole file, and ``-g``/``logs-grep`` filter it in Python, literally and
  ignoring case: the pattern was pasted into a ``shell=True`` command line,
  so ``just logs -f -g 'a;b'`` ran ``b`` as a command, and the recipes
  interpolated their arguments into the recipe shell. ``just logs-follow``
  uses ``tail -F`` and takes ``-n``/``-g``. Lines end at LF (the old viewer
  also split at a bare CR; ``logs-follow -g`` still does). Same viewer and tests as homepage. Remove ``just deploy-bootstrap``, ``OPS_LIBRARY_PATH`` and
  ``ANSIBLE_GALAXY_CMD``: ops-control deploys both hosts with pyinfra and no
  longer has the Ansible collections the recipe installed, so it failed.
  Remove ``scripts/prod_backup.py`` (it needed the Docker setup removed on
  2026-12-02), the ``SECURE_BROWSER_XSS_FILTER`` setting (Django ignores it
  since 4.0), an unused import and the commented-out Redis cache.

* Relock django-allauth 65.19.5 to 65.23.1, gunicorn 26.2.0 to 27.0.1 and
  psycopg/psycopg-binary 3.3.6 to 3.3.10; nothing else in ``uv.lock``
  changes. allauth 65.21.1 keeps the windows of one rate limit in separate
  cache entries and 65.23.0 fixes the limits for IPv4-mapped IPv6 client
  addresses (a denial of service on dual-stack setups); gunicorn 27 hardens
  its HTTP parser against request smuggling. No migration. Tests keep the
  locked allauth at 65.23.0 or later and gunicorn at 27.0.1 or later. The
  production ``default`` file cache keeps 10,000 entries for 600 seconds
  instead of Django's 300 for 300 seconds, so the random cull of a third of
  the entries, which can also drop live rate-limit and throttle counters,
  becomes rare instead of routine, and Wagtail renditions get their own
  ``renditions`` cache in a subdirectory of ``DJANGO_CACHE_LOCATION`` (cold
  after the deploy). Sentry profiling uses ``profiles_sample_rate`` instead
  of the deprecated ``_experiments`` key (same 1 % rate). See
  ``docs/login_rate_limits.rst``.

* Give the episode list of a show a link preview in ``bootstrap5`` and
  ``pp``: an og/twitter website card (title, description, list URL) with the
  show cover as JPEG rendition (target 1200×630, the card names the real
  size) instead of no card at all, and on page 1 of a podcast one
  ``PodcastSeries`` JSON-LD block with the MP3 podcast feed as ``webFeed``. The subscribe page ``/show/feed/`` gets its
  canonical link in ``bootstrap5``, and the about page a description. See
  ``docs/seo.rst`` “Link previews”.

* Relock django-cast to develop ``421ce264`` (from ``d46a0a64``): the
  transcript endpoints (``/transcripts/vtt/<pk>/``, Podlove and podcastindex
  JSON) answer 503 with ``Retry-After`` instead of a 500 when S3 is briefly
  unreachable, as on 2026-12-10 06:35 when a failed DNS lookup of the S3
  endpoint during the nightly package upgrade made botocore raise
  ``EndpointConnectionError``. The relock also brings the develop commits
  since ``d46a0a64``: Apple-compliant podcast feed artwork (migration
  ``cast.0097`` makes the JPEG feed artwork from the stored originals),
  ``cast.0096`` (help text only), the held-comment approval notice, the
  X-Robots-Tag for noindex blogs and the current German catalog.

* Update Wagtail 8.1 to 8.1.1 (range ``>=8.1.1,<8.2``) for its seven security
  fixes of 2026-12-07, among them stored XSS through ``TableBlock`` and
  information disclosure when copying pages recursively; nothing else in
  ``uv.lock`` changes and 8.1.1 adds no migration. A test keeps the locked
  Wagtail at 8.1.1 or later on the 8.1 line. Move allauth to its current
  settings names: ``ACCOUNT_LOGIN_METHODS = {"username"}`` and
  ``ACCOUNT_SIGNUP_FIELDS`` replace ``ACCOUNT_AUTHENTICATION_METHOD`` and
  ``ACCOUNT_EMAIL_REQUIRED`` with the same login and signup rules, so
  ``manage.py check`` and the worker start no longer show the two allauth
  deprecation warnings.

* Add the management command ``podcast_feed_check``: it checks the episodes
  of the podcast feeds for a missing duration (empty ``itunes:duration``),
  enclosures without URL or with a size of 0, an empty podcast author and item
  authors that render empty (with django-cast's default feed repository all of
  them), iTunes artwork that is missing, not JPEG/PNG or not a 1400 to 3000
  pixel square, and missing cover images, and exits non-zero on a problem. It writes
  nothing by default; ``--fill-missing-durations --apply`` probes and stores
  the missing durations with django-cast's ffprobe probe and retires the
  cached feeds (without ``--apply`` it only lists the audios). See
  ``docs/deploy.rst`` “Podcast Feed Check”.

* Serve static files through the security middleware: the production
  settings listed WhiteNoise twice, the first time in front of
  ``SecurityMiddleware``, so files under ``/static/`` went out without
  ``X-Content-Type-Options: nosniff``, ``Referrer-Policy`` and
  ``Cross-Origin-Opener-Policy`` and without the HTTPS redirect. WhiteNoise
  is now listed once, directly after ``SecurityMiddleware`` and before the
  CSP middleware; a test checks the order and the headers of a static file.
  Limit Wagtail document uploads to ``WAGTAILDOCS_EXTENSIONS`` (csv, docx,
  epub, key, odp, ods, odt, pdf, pptx, rtf, txt, xlsx, zip): ``.html``,
  ``.svg`` and other formats a browser renders as a page are rejected, and
  the media storage writes documents and staged bulk uploads with a fixed
  ``Content-Type`` per extension instead of the browser's header.
  Remove leftovers (#15): the ``.envs/.local`` Docker env files, Travis,
  ``.dockerignore``, ``.pylintrc``, the PyCharm ``.idea`` project and
  ``analytics_cron.sh``, which called the removed ``access_log_import``
  command. See ``docs/documents.rst``.

* Announce the podcast feeds for autodiscovery: every page of the show in
  ``bootstrap5`` and ``pp`` lists ``<link rel="alternate">`` for the MP3 and
  M4A podcast feeds first, then the blog's RSS and Atom feeds, so a podcast
  app given ``https://python-podcast.de/show/`` finds a feed with episodes
  instead of the blog feed without enclosures. The list header of ``pp``
  links the MP3 podcast feed and the subscribe page under “Abonnieren”
  instead of the blog feed (“Link to RSS feed”), and its “Description”
  heading reads “Beschreibung”. The links and the pp feed section appear
  only when django-cast's feed lookup resolves the slug to the show being
  rendered (not for view restrictions, slugs shared with another live blog
  on the same site, unpublished shows or non-ASCII slugs). Enhanced navigation
  (``persistent-player.js`` and its minified build) takes the destination's
  feed links over. See ``docs/seo.rst`` “Feed autodiscovery”.

* Remove the skeleton placeholders from the pp theme: the layout declares the
  site language instead of ``en-US``, the description is the page's search
  description (or its title) instead of “Description of my site”, and a real
  header and footer link the show, impressum and privacy policy. The ``title``
  block holds only the text in pp as in bootstrap5, posts get the
  ``(python-podcast)`` suffix like episodes, and the about, impressum and
  privacy pages, the pp error pages and the rate limit page get German titles
  instead of an empty ``<title>``. The rate limit page now uses the active
  theme; for the ``plain`` theme, whose layout these pages cannot fill, the
  flat pages and the rate limit page use the site default theme, or
  ``bootstrap5`` when that is ``plain`` too. Newsletter
  pages label their title and text with the language of the template
  django-cast rendered (``en`` for its fallback); enhanced navigation takes
  the title language over with the title. See README “Episode titles and
  bookmarks”.

* Finish issue #27 in the pp theme and in the default bootstrap5 theme. In
  pp, posts without an episode get a canonical link. In both themes,
  follow-up list pages (``?page=2``) point to themselves instead of page 1
  when the query holds only ``page`` and tracking parameters (any other
  parameter, even an empty one, keeps the unfiltered list as canonical), and
  transcripts point to the episode transcript URL as canonical
  (``/transcripts/html/<pk>/`` without an episode is ``noindex``); pp gets
  its own transcript template. Add ``/sitemap.xml`` with the live, public
  pages, without shows marked ``noindex`` and their pages and without the
  redirecting site root, and name it in robots.txt. See ``docs/seo.rst``.

* Send a ``Content-Security-Policy-Report-Only`` header on the responses of
  the Django views (PP-6) and log the violation reports posted to ``/csp-report/`` with size,
  per-request and per-minute limits. Nothing is blocked yet. See
  ``docs/csp.rst``.

* Relock django-cast to develop ``d46a0a64`` (from ``0ef9514f``): gallery
  signatures stay correct when two changes to the same gallery's images run
  at once on PostgreSQL (the gallery row is locked before the membership is
  read; an add that races with an image deletion or with clearing an image's
  galleries can still leave another gallery's signature stale), and the
  editor API returns stored paragraphs
  with inline media as placeholders that keep them unchanged on PATCH. The
  Voxhelm token fingerprint is now an explicit SHA-256 HMAC; a Voxhelm
  settings page opened before the deploy asks for a reload when it changes
  the token. No migration.

* Move the S3 media storage class to ``python_podcast.core.storage`` and point
  the ``default``, ``production`` and ``cast_public_transcripts`` aliases at
  it. The aliases named ``config.settings.local.CustomS3Boto3Storage``, so the
  first use of a storage in staging or production imported the development
  settings, which set ``debug`` in the shared template options to ``True``.
  The storage properties stay the same (``public-read``, no overwrite of
  existing keys). The class no longer carries the ``_save_content`` override,
  which django-storages 1.14 never calls. A test resolves the three aliases
  with synthetic production settings in a fresh process and checks that
  template debug stays off.

* Relock django-cast to develop ``0ef9514f`` (0.2.71 development, from
  ``eebb9409``): the newsletter with double opt-in and one-click unsubscribe,
  and the December Django security minimums. Adds migrations for the
  newsletter tables.
* Offer "Neue Folgen per Mail" on the show page of the pp theme once the
  newsletter is enabled in Wagtail's newsletter settings, render the
  confirmation and unsubscribe pages in the pp layout, run newsletter tasks
  on the transcript worker (``cast_transcripts``) and describe the newsletter
  in the privacy policy. The newsletter stays off until a sender is allowed;
  see ``docs/newsletter.rst``.

* ``docs/deploy.rst`` runs the dependency-update test suite on PostgreSQL;
  the show-notes row-lock tests fail on SQLite.

* Update the production lockfile to Django 6.1.4 for the December security
  fixes and test the minimum patch level on the 6.1 line.

* In the pp theme, use the SEO or page title with the ``(python-podcast)``
  suffix for episode bookmarks and publish the canonical episode URL without
  query parameters. The episode list falls back to its page title when its
  SEO title is empty.

* Clear all cell outputs and execution counts in
  ``notebooks/accesslog.ipynb`` and ``notebooks/access_log_utf8_bug.ipynb``.
  The outputs listed visitor IP addresses (with geolocation) from an access log.
  Two commented-out lines in ``accesslog.ipynb`` now use the documentation
  address ``192.0.2.1``. Older commits still contain the data; the history was
  not rewritten.

* Remove the unused cookiecutter-django Docker setup (``compose/``) and
  its Docker pages ``docs/docker_ec2.rst`` and ``docs/pycharm/``. Deployments go
  through ops-control. ``scripts/prod_backup.py`` and ``docs/install.rst`` say
  that the legacy backup producer needed that setup.

* Relock django-cast to the 0.2.70 release (develop ``eebb9409``, tag
  ``0.2.70``, from ``766c225f``): gallery modal renditions and navigation
  after image deletions, transcript and media sync robustness and smaller
  fixes; no migration. Rollback in ``docs/deploy.rst`` (2026-12-01
  django-cast 0.2.70).

* Sync recovered minified assets before replacing live files during rollback.
* Preserve the minifier's original error when closing its lock fails, and
  report whether assets were installed when lock close fails after success.

* Preserve generated player assets when a candidate write is incomplete or a
  CSS or JavaScript source changes during generation or staging.

* Start the full-page fallback immediately when enhanced navigation rejects
  a response body whose cancellation is still pending.
* Cancel unread response bodies that arrive after an enhanced navigation has
  been superseded, including when transport abort is unavailable.
* Fall back to a full page load when streamed enhanced-navigation HTML contains
  malformed UTF-8, leaving the current page intact until the browser takes over.
* Preserve the deadline of an enhanced navigation started from a swap callback
  and prevent the superseded swap from moving focus.

* Reject forced show-note writes if the selected historical revision is
  removed or its body changes before the write.
* Report settled show-note conversion progress on Ctrl-C and identify any
  episode whose outcome is unconfirmed.
* Report committed show-note conversion progress when a receipt or the final
  summary cannot be written or flushed to stdout.
* Report the last processed episode and committed revision counts when episode
  selection stops on a database error.
* Include the last episode's publication outcome and the failures and conflicts
  of all processed episodes in these interruption diagnostics.

* Scope build cleanup to this checkout's generated root directories.
* Remove bytecode and editor backups inside the checkout, skip dependency
  environments and Git metadata, and report cleanup failures.

* Refuse a PostgreSQL port conflict before starting development services and
  use the selected server port as Django's default.
* Publish a local PostgreSQL cluster only after successful initialization and
  give recovery instructions for an existing incomplete directory.

* Scope development cleanup and interrupts to the live supervisor for this
  checkout, and return the Honcho exit status from both logged dev modes.

* Move the React theme to cast-react ``v0.0.13`` (from ``v0.0.12``) and the
  Vue.js theme to cast-vue ``v0.0.30`` (from ``v0.0.29``; Git tags, not on
  PyPI). The subscribe pages offer and recommend only feed formats that cover
  every episode, and linked feeds list only public posts. Rollback in
  ``docs/deploy.rst`` (2026-11-30 Feed availability and visibility fixes).

* Move the Vue.js theme to cast-vue ``v0.0.29`` (Git tag, not on PyPI; from
  ``3f27333``). The podcast keeps its "Subscribe" link; written blogs on the
  same theme say "Feeds", and a post whose body starts with its cover image
  shows that image once. Rollback in ``docs/deploy.rst`` (2026-11-29 Blog
  feeds label and single cover).

* Move the React theme to cast-react ``v0.0.12`` (from ``v0.0.11``) and the
  Vue.js theme to cast-vue ``3f27333`` (from ``7928378``; Git commit, not on
  PyPI). The two themes now look clearly different: React has a podcast-app
  layout with the show in a left column and episode cards, Vue.js a centred
  magazine layout with a large cover. Mastodon and LinkedIn links appear right
  below the podcast app buttons and on the subscribe page. Rollback in
  ``docs/deploy.rst`` (2026-11-28 Theme layouts).

* Move the React theme to cast-react ``v0.0.11`` (from ``v0.0.10``) and the
  Vue.js theme to cast-vue ``7928378`` (from ``c52e95c``; Git commit, not on
  PyPI). The subscribe page of both themes now recommends the M4A feed instead
  of MP3 (better sound at the same size, plays in every common podcast app);
  MP3 stays available among the other formats. Rollback in ``docs/deploy.rst``
  (2026-11-28 M4A recommendation).

* Move the React theme to cast-react ``v0.0.10`` (from ``v0.0.9``) and the
  Vue.js theme to cast-vue ``c52e95c`` (from ``f71c75d``; Git commit, not on
  PyPI). Both themes now offer the same Appearance menu in the header: the
  button shows the current choice and opens Light, Dark and System (default:
  follow the device) instead of cycling on click. The choice is shared between
  both themes and applied before the page paints. Rollback in
  ``docs/deploy.rst`` (2026-11-27 Appearance menu).

* Move the Vue.js theme to cast-vue ``f71c75d`` (from ``caa1386``; Git
  commit, not on PyPI). Links keep working when the blog address is delivered
  as a full URL (needed for wersdoerfer.de; python-podcast is unchanged).
  Rollback in ``docs/deploy.rst`` (2026-11-27 cast-vue f71c75d).

* Move the Vue.js theme to cast-vue ``caa1386`` (from ``7684476``; Git
  commit, not on PyPI). The footer with the site name and theme selection now
  sits on the page background with a thin line in the content column instead
  of a separate white or dark band. Rollback in ``docs/deploy.rst``
  (2026-11-27 cast-vue caa1386).

* Move the React theme to cast-react ``v0.0.9`` (from ``v0.0.8``). The Month,
  Order and Site theme menus open on a solid, theme-coloured surface instead
  of the translucent system menu, with a checkmark on the current choice and
  year headings in the Month list; the expanded tag and category lists get a
  solid background. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-react
  v0.0.9).

* Move the React theme to cast-react ``v0.0.8`` (from ``v0.0.7``). Readers
  see a labelled "Subscribe" link in the header (written blogs: "Feeds"),
  podcast app links on the post list and episode pages, and follow links in the
  footer; the feed page becomes a subscribe page with app buttons, a copyable
  MP3 feed address, the other formats and the blog feeds. Rollback in
  ``docs/deploy.rst`` (2026-11-27 cast-react v0.0.8).

* Move the Vue.js theme to cast-vue ``7684476`` (from ``062fa8e``; Git
  commit, not on PyPI). Visitors can now subscribe from every Vue.js page: a
  "Subscribe" link in the header, Apple Podcasts, Overcast, Pocket Casts,
  Spotify, YouTube and RSS links on the archive and below the episode player,
  and follow links in the footer. ``/show/feed/`` becomes a subscribe page with
  app buttons, a copyable feed URL for the recommended format and the other
  formats. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-vue 7684476).

* Move the React theme to cast-react ``v0.0.7`` (from ``v0.0.6``). Dropdown
  arrows sit inside the field with room to the edge in light and dark mode,
  and the footer theme switcher lines up with the header and stacks on
  phones. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-react v0.0.7).

* Move the Vue.js theme to cast-vue ``062fa8e`` (from ``cdc53e4``; Git
  commit, not on PyPI). The sort and site theme selects get an inset chevron
  and the theme's control style in light and dark, the footer theme switcher
  stacks on phones and shows the theme that renders the page, the theme
  chooser page becomes an aligned grid that marks the current theme, and the
  archive, tag search, date range, chips, pagination and header controls share
  one style. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-vue 062fa8e).

* Move the React theme to cast-react ``v0.0.6`` (from ``v0.0.5``). Episode
  lists show each episode's overview with a "Read more" link to the full
  episode page, and list rows never show the detail part. Rollback in
  ``docs/deploy.rst`` (2026-11-27 cast-react v0.0.6).

* Move the Vue.js theme to cast-vue ``cdc53e4`` (from ``785a147``; Git
  commit, not on PyPI). The tag filter shows the most-used tags plus a tag
  search and an alphabetical index instead of one pill per tag; the archive
  lists years with counts and opens the months of a year; the custom date
  range is folded away; active filters appear as removable chips above the
  list. The feed page, transcripts, the theme chooser, error pages and the
  Impressum, Über uns and account pages get the theme's header, footer and
  styles instead of a bare fallback. Rollback in ``docs/deploy.rst``
  (2026-11-27 cast-vue cdc53e4).

* Move the React theme to cast-react ``v0.0.5`` (from ``v0.0.4``). The tag
  filter shows the ten most-used tags and opens the rest as a searchable A-Z
  index instead of one pill per tag; the custom date range folds below the
  month menu; list rows show a cover only once; the phone header keeps its
  links on one line. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-react v0.0.5).

* Move the React theme to cast-react ``v0.0.4`` (from ``v0.0.3``). Tags and
  categories are ordered by post count, months are one select grouped by
  year, and the feed page, transcripts, the theme chooser and the Impressum,
  Über uns and account pages get the theme's header and styles instead of a
  bare fallback. Rollback in ``docs/deploy.rst`` (2026-11-27 cast-react v0.0.4).

* Move the Vue.js theme to the cast-vue redesign (Git commit ``785a147``, from
  ``b82a2e6``; not on PyPI). The new reading design has a light/dark switch
  and an episode list with search and filters in a side column. A lightweight
  audio player replaces Podlove within the Vue.js theme and supports chapters,
  transcripts and playback speed. Playback continues across page changes
  with controls in a bottom bar. Only readers who choose Vue.js in the theme
  chooser or visit a blog set to ``vue`` see the redesign. The package ships
  its built bundle (no Node.js build on the server). No migration. Rollback
  in ``docs/deploy.rst`` (2026-11-27 cast-vue redesign).

* Offer the React theme (cast-react ``v0.0.3``, from its Git tag; not on
  PyPI) in the theme chooser next to Vue.js, Bootstrap 5 and Python Podcast.
  It is installed as ``cast_react``, ships its built bundle (no Node.js build
  on the server) and is only used where a reader picks it or a blog sets it
  as its theme. Rollback in ``docs/deploy.rst`` (2026-11-27 React theme).

* Relock django-cast to develop ``766c225f`` (from ``d4f29f33``),
  cast-bootstrap5 to ``44aece3`` (from ``8a11f2b``) and django-indieweb to
  develop ``47a983a`` (from ``3faf52a``). Uncached podcast feeds no longer ask
  the media storage for every enclosure size: a size read from storage is now
  stored with its file name. Also included: the "Cache file sizes" admin
  action keeps concurrent editor changes, chapter saves no longer overwrite
  unrelated chapters on retry, replaced theme-switcher controls show the
  current colour mode, and Webmentions with an out-of-range date or a
  ``#author`` link to another page are stored correctly. No migration; see
  ``docs/deploy.rst`` (2026-11-27 relock).

* Keep show-note headings other than ``h3`` as HTML when converting legacy
  show notes, with the list that follows them. Both show-note blocks render
  ``h3``, so an ``h4`` subsection (or an ``h2`` above the sections) was
  flattened to the same level before. ``h3`` sections still convert, and
  stored show-note blocks keep rendering ``h3``.

* Keep visible spaces such as ``&nbsp;`` between a show-note heading and its
  list, between list items and at the edges of preserved show-note prose.
  The converter dropped them because it treated every Unicode space as
  collapsible HTML whitespace; ordinary indentation still converts.

* Keep crawlers that honour ``robots.txt`` out of the episode index filter URLs:
  ``robots.txt`` now disallows the ``date_facets``, ``tag_facets`` and
  ``category_facets`` query parameters, as first (``/*?tag_facets=``) or later
  (``/*?*&tag_facets=``) parameter. Filter URLs were about a quarter of all
  requests, and about 45% of those came from such crawlers. Unfiltered index
  pages, their pagination, episodes, feeds and other query parameters (such as
  ``utm_tag_facets``) stay crawlable.

* Keep flat show-note items with line breaks between meaningful lines as
  HTML, preserving the line boundaries while eligible siblings still convert.

* Abort legacy backup downloads on short staging writes or a staged size
  mismatch before publishing or restoring the backup.

* Keep show-note groups with text or markup following their nested list as
  HTML, preserving the order of the links and the trailing content.

* Preserve show-note items with blank link titles as HTML, including items
  with a blank title on an extra link or a nested sub-link.

* Convert legacy sibling detail sections while preserving existing structured
  show notes. A subsequent publish can reuse the converted draft. ``--force``
  still needs a body whose details are all legacy, so a sibling converted from
  an already mixed body cannot be regenerated with it.

* Reapply forced show-note conversions only to detail sections changed by the
  converter, preserving current draft edits in other sections.

* Preserve attributed inline wrappers around show-note list separators,
  including attributes on nested elements.

* Keep blank HTML comments and other non-text nodes directly inside outer or
  nested show-note lists.

* Reject core media JUnit reports that change during reading or whose byte
  count differs from the reported file size.

* Report missing JUnit evidence for the seven required core media cases when
  pytest exits successfully without writing the report.

* Match forced show-note conversions to current detail blocks by ID, keeping
  newly added and reordered sections in place. Report missing or ambiguous
  historical matches before writing a revision.

* Keep HTML comments and escaped literal text intact in preserved show-note
  paragraphs during conversion.

* Keep attributed line breaks in show-note prose and list items, including
  fragment targets between a heading and a list.

* Preserve show-note lists with HTML attributes as prose, including nested
  list wrappers with fragment targets.

* Preserve show-note list items with anchor attributes beyond ``href`` as
  prose, keeping fragment targets and download filenames in list order.

* Try the next resolved Fediverse address when opening a socket fails,
  within the existing upstream deadline.

* Relock django-cast to develop ``d4f29f33`` (0.2.70 development state; from
  ``e0c632ad``), cast-bootstrap5 to ``8a11f2b`` (gallery opening fixes; from
  ``b7f16729``) and django-indieweb to develop ``3faf52a`` (0.7.1 plus the
  unreleased 0.7.2 changes; from ``7ab7a8ef``). Readers see, among others, a
  single stable podcast RSS build date. django-indieweb adds migrations
  ``indieweb.0032`` and ``indieweb.0033``; upgrade checks and the rollback
  step for them are in ``docs/deploy.rst`` (2026-11-25).

* Remove the failed-login throttle on the Django admin and Wagtail admin
  logins (``python_podcast.users.login_throttle``) together with its
  ``api_token_auth_throttle`` cache, ``ADMIN_LOGIN_THROTTLE_LOCK_PATH``, the
  ``DJANGO_ADMIN_LOGIN_CLIENT_RATE``/``DJANGO_ADMIN_LOGIN_USERNAME_RATE``
  settings and the ``filelock`` dependency. Admin accounts rely on long,
  randomly generated passwords; failed admin logins no longer get ``429``.
  allauth's own rate limits, ``ALLAUTH_TRUSTED_PROXY_COUNT`` and the limited
  Wagtail password reset stay. The ``api-token-auth-throttle/`` directory and
  ``admin-login-throttle.lock`` under ``DJANGO_CACHE_LOCATION`` are no longer
  used and can be deleted. ``docs/admin_login_throttle.rst`` is now
  ``docs/login_rate_limits.rst``.

* ``commands.py switch-to-*`` and ``just minify-static`` keep their
  checkout-local lock files but take them with ``fcntl.flock`` from the
  standard library instead of ``filelock``.

* Limit the core media gate's JUnit input to a regular file of at most 1 MiB
  and reject XML document type declarations.

* Require a single passing JUnit suite with matching summary counters for the
  seven core media cases, and reject suite-level failure indicators.

* Preserve Fediverse discovery gateway responses and failure markers when
  warning dispatch raises. HEAD responses remain bodyless.

* Validate every generated asset recovery record before rollback. Preserve
  the outputs and pending journal if a recovery record is missing or invalid.

* Skip generated asset publication after recovery when all output bytes
  already match the generated set.

* Copy generated asset recovery backups in bounded chunks and check their
  sizes before publication. Refuse publication if source metadata or output
  paths change during backup staging.

* Show retry controls when the current dock audio fails to load, and ignore
  errors from retired audio elements. Retry rebuilds the failed episode from
  the dock's own payload copy, also after navigating away from its page.

* Wait for the dock's own exit animation or its fallback before dismissing the
  player and restoring focus.

* Report an edit conflict under the requested slug if an explicitly selected
  show-note conversion target is renamed before it is loaded.

* Use the episode's write database for show-note conversion locks, publication
  verification, and commit receipts in routed deployments. Report rolled-back
  conversions as failures.

* Require autocommit for show-note conversion with ``--apply`` or ``--publish``
  so revision receipts follow each episode's commit. Dry runs still work inside
  a transaction.

* Validate explicit show-note conversion slugs using only episode IDs and slugs,
  then load the selected episode bodies in batches.

* Return ``502`` for conflicting upstream ``Content-Type`` fields on Fediverse
  discovery responses.

* Preserve all upstream ``Content-Encoding`` fields in wire order on Fediverse
  discovery responses.

* Resolve profile edits by account ID and redirect to the profile URL for the
  username loaded from that account. Return 404 if the account is missing.

* Limit profile saves to the display name, preserving concurrent changes to
  other account fields. Return 404 if the account is removed before the save.

* Return ``502`` for Fediverse discovery redirects with multiple upstream
  ``Location`` fields.

* Preserve all upstream ``Cache-Control`` directives on Fediverse discovery
  responses, including directives sent in separate header fields.

* Paginate the staff account directory in username order, with 50 accounts
  per page and Previous and Next links.

* Keep the localized duplicate-username message scoped to the admin account
  creation form and use Django's case-insensitive duplicate check.

* Stop Webmention Link discovery at the first matching advertisement and
  preserve existing headers over 8,192 characters without scanning them.

* Let custom template responses with nonmapping contexts render with their
  supplied headers.

* Reject Fediverse discovery responses whose known body length exceeds 1 MiB
  before reading the body.

* Return ``504`` when the Fediverse upstream deadline has elapsed, including
  when the socket shutdown timer has yet to run.

* Resolve relative Webmention discovery targets against the request URI before
  checking for an existing link to the endpoint.

* Preserve Webmention links anchored to another resource and still advertise
  the endpoint for the current page.

* Skip cached play cards whose content type disappears during a routed
  lookup, keeping the other cards playable.

* Use the current blog's fallback cover for cached play cards after an
  episode moves between blogs.

* Sync staged assets, recovery copies and the pending minifier journal before
  replacing any generated asset. On macOS the syncs use ``F_FULLFSYNC``.

* Sync the published or restored generation before retiring the minifier
  journal, and preserve recovery copies until that retirement is durable.

* Reject ambiguous show-note conversion slugs before processing the selection
  and report the matching episode IDs.

* Confirm the submitted show-note revision is live or scheduled before
  reporting publication, and flag unconfirmed attempts with their revision IDs.

* Resolve persistent play cards and their covers on the database that supplied
  the card or owns the overview. Keep found and missing card IDs scoped to that
  database on each request.

* Skip poster prefetches for cached overview cards marked as having no audio.

* Keep an existing Webmention discovery link for the same endpoint and
  preserve the order of the response's other Link values.

* Convert the show-note archive in bounded primary-key batches. Close each
  selection cursor before writing revisions and defer newly appended episodes
  to the next run.

* Count newly created and published show-note revisions separately, including
  in batches with failures or conflicts.

* Report the committed revision ID when show-note conversion encounters a
  failed post-commit callback, and flag the follow-up for separate recovery.

* Keep headings with HTML attributes (on the heading or on a ``<b>``,
  ``<strong>`` or ``<br>`` inside it) and their following lists in prose during
  show-note conversion, preserving fragment targets and metadata.

* Preserve literal heading text during show-note conversion by recognizing
  only HTML ``<br>`` elements as line breaks.

* Keep cached episode listings renderable after a page is deleted. Remember
  missing pages for the request and omit their persistent play actions.

* Publish one persistent player payload per audio and post in a page render.
  Repeated blocks keep their play controls and share that payload.

* Limit forced show-note conversion to the newest 100 revision bodies per
  episode when the live body lacks legacy detail. Report a failure if older
  revisions remain and the search found no legacy detail.

* Refuse an explicit show-note conversion selection if any requested episode
  slug is unknown, before processing or writing revisions.

* Upgrade Wagtail 8.0.1 to 8.1 (range ``>=8.1,<8.2``) and relock django-cast
  to develop ``e0c632ad`` (release 0.2.68 plus the 0.2.69 version bump; from
  ``c290ec1a``), the revision the homepage runs, with the Wagtail 8 hook order
  and media chooser fixes. draftjs-exporter moves to 7.3.1 with Wagtail.
  Neither package adds migrations in this range.

* Allow one minified asset generator per checkout from source reads through
  recovery. A competing run exits immediately and can be retried.

* Recover interrupted minified asset publication from a checkout-local journal.
  The next run restores the previous generation before reading sources, even
  after a forced kill, and can retry recovery if a restore failed.

* Refuse symlinked, hard-linked and other non-regular minified asset outputs,
  listing all affected paths before recovery or staging.

* Count allauth rate limits per client behind Traefik: production and staging
  set ``ALLAUTH_TRUSTED_PROXY_COUNT`` from ``DJANGO_NUM_PROXIES`` (default 1).
  Before, every request counted against Traefik's ``127.0.0.1``, so one client
  could lock all editors out of ``/accounts/login/`` and the password reset.

* Limit the Wagtail admin password reset (``/cms/password_reset/``) with
  allauth's ``reset_password`` rate and key, shared with
  ``/accounts/password/reset/``; it previously sent unlimited reset emails.

* Lock the development-only Tornado (Jupyter) at 6.6.1 for GHSA-5cjw-f85j-cv6r.

* Admit exactly one bounded, successful legacy backup announcement. Bound SSH,
  command, SFTP and close phases; stage private downloads, verify stable size and
  complete bounded gzip/SQL content, and publish without overwriting old backups.
  Transfer or cleanup uncertainty stops before any local restore.

* Make the legacy production-transfer helper inert on import, validate local
  identities and pass downloaded paths as literal process arguments. Remove its
  independent Docker/SQL restore and automatic role creation; delegate to the
  maintained staging/cutover restore with explicit existing-database confirmation.
  The new ``check-local-restore`` command runs those restore preconditions before
  the helper contacts production.

* Log Fediverse upstream failures with fixed categories and discovery paths;
  omit raw exception, query, status, header and redirect text while preserving
  generic 502/504 responses and timeout/capacity/protocol distinctions.

* Vary every Fediverse discovery proxy response on ``Accept`` to separate
  cached representations; preserve supported upstream variation and wildcard
  no-reuse semantics, and keep gateway ``HEAD`` responses bodyless.

* Settle the delayed-transcript browser-test gate after rejected JSON reads too:
  switching episodes correctly aborts the retired player's response body. Keep
  both response orders, exact fetch counts and current-episode cue assertions;
  add a browser-free regression for successful, aborted and invalid JSON bodies.
* Load the comments stylesheet on every pp page (navigation asset set
  ``pp-v2``) instead of giving comment-enabled posts their own ``pp-v1+comments``
  set: that marker forced a full page load when navigating from such a post,
  which stopped the persistent player in the pp theme.
* Stage and recover the generated asset set on handled publication failures.
* Bound asynchronous player readiness and retire stale waits on switch/close;
  expose an explicit playback retry after expiry.
* Select forced shownote sources deterministically with revision/digest receipts
  (SHA-256 over UTF-8 JSON); per-episode reports keep block counts and order;
  emit committed progress immediately and continue independent episode failures
  with a nonzero summary.
* Require matching navigation asset markers before partial swaps, and iterate
  shownote archives without retaining every full episode body.
* Establish the destination URL before connecting navigation content and retire
  old htmx node work before processing the replacement through a cleanup-running
  ``htmx.swap`` delete; comment-enabled pp posts advertise their own navigation
  asset marker.

* Bound enhanced-navigation HTML to 2 MiB before parsing; cancel oversized
  streams and use one native-navigation fallback.
* Retire pending enhanced navigation on a newer native same-page fragment click.
* Serialize development/Git source switches through validation, atomic source
  publication and environment sync, retaining failed-sync recovery.
* Clear partially constructed docks after synchronous player/panel connection
  or initial play failures; retain the original error and allow explicit retry.
  Errors raised while tearing down the previous dock do not fail the new one.

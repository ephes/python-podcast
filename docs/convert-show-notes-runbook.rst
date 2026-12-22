Shownote Conversion Runbook
===========================

This runbook covers converting legacy episode *detail* shownotes (free-form
rich-text HTML) into the structured show-note blocks added in commit
``53f2fab`` (``show_note_heading``, ``show_note_link_list``,
``show_note_sponsor``).

The conversion is performed by the ``convert_show_notes`` management command.
It is deliberately conservative and safe to run repeatedly on staging or
production *after a database backup*.

What the command does
---------------------

* Rewrites only the ``detail`` body section; the ``overview`` section is never
  touched.
* Converts only ``paragraph`` children whose HTML actually contains shownote
  structure. Every other child (``image``, ``audio``, ``gallery``, ...) is
  preserved verbatim and in place.
* Splits a paragraph by headings (``h1``–``h6``):

  - a standalone ``h3`` heading becomes ``show_note_heading``;
  - an ``h3`` heading immediately followed by an eligible ``ul`` becomes a
    ``show_note_link_list``. Ordered lists stay in prose with their numbering;
  - both show-note blocks render their heading as ``h3``. A heading of any
    other level (``h1``, ``h2``, ``h4``–``h6``) therefore stays original HTML
    with a warning, together with a list that follows it, so a nested outline
    such as ``h3`` sections with ``h4`` subsections keeps its hierarchy.
    Neighbouring ``h3`` sections still convert, and already stored show-note
    blocks keep rendering ``h3``;
  - contact/intro prose stays as a ``paragraph``. Preserved HTML keeps
    comments as comments, including in comment-only segments, and escaped
    literal text stays text.

* Per link item it extracts ``prefix`` (text before the first link),
  ``title``/``url`` (first link), ``extra_links`` (further inline links) and a
  short ``note`` (trailing explanatory text, with leading ``|`` / dash
  separators stripped).
  If any link title is blank after whitespace normalization, the whole item
  stays as original HTML with a warning, including when the blank title is on
  an extra link or a nested sub-link. Eligible sibling items still convert.
* A list item shaped as a *topic label + a nested unordered list of single-link
  sub-items* is flattened into one item: the label becomes the ``prefix``, the
  first sub-link the main link, the rest ``extra_links``, and a lone sub-item
  note the item ``note``. This covers the common ``Django 5.0 -> Release Notes /
  What's new`` shownote shape without nesting.
  A numbered sub-list keeps the whole topic in HTML so its steps retain
  their numbering. An HTML attribute on a list item (for example a fragment
  target such as ``id="install"``) keeps that item in HTML. If the item is
  inside a group, the whole group stays together. The warning names the
  section and gives the reason. Eligible siblings still convert in order.
  If text or markup follows the nested list inside the parent item, the group
  stays as original HTML with a warning so the trailing content remains after
  its links. Ordinary whitespace still allows the group to convert.
* Anything ambiguous — block-level content, list items without a single
  ``http(s)`` link, non-separator text *between* links, or a nested group that
  would lose structure (a sub-item with multiple links or its own prefix, more
  than one note, more than six sub-items, or nesting deeper than two levels) —
  is preserved as a ``paragraph`` (under its heading) with a warning, rather
  than risk a lossy conversion.
* The structured fields are **plain text**, so markup they cannot hold is never
  flattened away. The section or item stays original HTML, with a warning:

  - a heading without HTML attributes is converted when it consists of text,
    optionally wrapped in ``<b>``/``<strong>`` (a heading renders bold anyway).
    Only actual ``<br>`` elements count as line breaks. Leading and trailing
    breaks are ignored. A heading that contains an image, SVG, embed, iframe,
    link, ``<code>``, ``<em>``, a comment or a line break between words is
    preserved verbatim, and the list that follows it stays prose with it.
    Headings with attributes such as ``id``, ``lang`` or ``data-*``, on the
    heading itself or on a ``<b>``/``<strong>``/``<br>`` inside it, also stay
    in prose with their lists, preserving fragment targets and metadata;
  - an unordered list with HTML attributes stays whole in prose, preserving
    its wrapper and attributes. A nested list with attributes keeps its parent
    item in prose, while eligible sibling items can still convert;
  - comments and other non-text nodes directly inside a list keep that list
    in prose, even if the nodes contain only whitespace. For a nested list,
    the parent item stays in prose. Ordinary formatting whitespace between
    list items still allows conversion;
  - only collapsible HTML whitespace (spaces, tabs, line breaks, form feeds
    and zero-width spaces) counts as formatting between a heading and its
    list, between list items, around a nested list and at the edges of
    preserved prose. A visible space such as ``&nbsp;``, an em space or an
    ideographic space keeps the heading's list (or the whole list) in prose
    with the space where it was. Inside accepted items, prefix, link title and
    note text is still normalized as before (``&nbsp;`` becomes a space);
  - a break with HTML attributes stays in prose. Between a heading and a
    list it keeps the list in prose with it, and inside a list item it keeps
    the item in prose. Bare breaks between a heading and a list still allow
    the list to convert. A bare break between meaningful lines of text or
    links, directly or inside a plain separator wrapper such as
    ``<span><br></span>``, keeps a flat item in prose with a warning. Leading
    and trailing padding breaks still allow conversion;
  - a list item is converted only when its prefix, link titles and note are
    unformatted text. Inline formatting around real text (``<strong>``,
    ``<b>``, ``<em>``, ``<i>``, ``<code>``, ``<sub>``, ``<sup>``, ``<small>``,
    ``<u>``, ``<span>``), any element inside a link, and comments keep that item
    as prose. An anchor with attributes beyond ``href`` also stays in prose,
    preserving fragment targets such as ``id`` and filenames from ``download``.
    The other items of the same list still convert, in order. The same
    applies to the topic label and sub-items of a nested group. Inline wrappers
    around whitespace or separators stay in prose if the wrapper or any
    element inside it has attributes. A bare separator wrapper such as
    ``<b> | </b>`` still converts.

* Is **idempotent**: details that already contain ``show_note_*`` blocks are
  skipped independently, so an episode with structured notes in one detail can
  still have a legacy sibling converted. The command reads the latest draft
  revision so re-running never duplicates a conversion.

Safety model
------------

* The default is a **dry run**: nothing is written. The command prints, per
  episode, the before/after detail child block types, any warnings, and whether
  it *would* change.
* ``--apply`` creates a Wagtail **draft revision**. The live page is unchanged
  until the revision is published, so the conversion can be reviewed in Wagtail
  before going live.
* ``--publish`` publishes the created revision (implies ``--apply``). It only
  ever puts the conversion live; see `Publish conflicts`_.
* ``--publish`` never makes an episode public. An episode that is not live
  (never published, withdrawn or waiting for its go-live date) only gets the
  converted draft, as with ``--apply``. The report says ``not published: the
  episode is not live`` and the summary counts such episodes; this is not an
  error. A go-live date that was already approved stays with the revision it
  was approved for, so that one goes live unconverted. Publish or schedule the
  converted draft in the Wagtail admin.
* Repeat ``--slug <slug>`` to select episodes. Every distinct slug must identify
  exactly one episode across all podcasts. The command reports unknown slugs and
  lists candidate page IDs for ambiguous slugs, then rejects the entire
  selection before loading episode bodies. To retry, use the page ID of the
  intended episode, for example ``python manage.py convert_show_notes --episode-id 42``.
  Repeat ``--episode-id`` to select several episodes. Use one selector type per
  invocation. An unknown ID rejects the entire selection, and repeated IDs are
  processed once. With a valid selection, the command loads
  the selected episodes in batches of up to 20, in primary-key order.
  Each loaded episode must still have the selected ID and slug. If it is
  renamed or deleted before loading, the command reports an edit conflict
  under the originally selected slug, leaves that episode untouched and continues with
  the other selections.
  Omit both selectors to process the full archive.
* ``--force`` re-converts from the original legacy body, ignoring the "already
  converted" guard. Use it to regenerate conversions after the converter has
  been improved. It uses the live body if it is still legacy. Otherwise it
  searches the newest 100 revisions for a body in which no ``detail`` section
  contains ``show_note_*`` blocks. A body that was already mixed when it was
  converted (one structured detail next to a legacy sibling) has no such
  version, so ``--force`` cannot regenerate that sibling; it reports "no
  legacy body to re-convert" or the search limit described below.
  The conversion matches only the historical ``detail`` sections it changes to
  the current draft by block ID. It keeps the draft's section order, untouched
  and additional details, and the current ``overview`` and other body sections.
  A missing ID is tolerated when both bodies contain exactly one detail. If a
  changed historical section has been removed or its ID cannot be matched
  uniquely, the command reports a historical detail conflict, including in a
  dry run. It writes no revision
  for that episode and continues the batch. Inspect the current detail
  sections against the reported source revision before retrying.
  If the history ends without a legacy body, the episode is skipped with "no legacy body to re-convert" (its legacy
  body was overwritten and never saved as a revision). If older revisions
  remain after the search, the episode fails with "legacy revision search limit
  reached", with no draft created or published; other episodes still run.
  Retrying unchanged fails the same way. In both cases, restore that episode's
  legacy body first: save it (for example from a backup, or copied from an older
  revision) as the live body or as a new revision, then re-run ``--force``.

Archive stages
--------------

To create drafts for up to three episodes at a time, start with::

    python manage.py convert_show_notes --limit 3 --apply

The command prints the initial highest episode ID before processing. Each
completed stage with more work prints a continuation command, for example::

    python manage.py convert_show_notes --limit 3 --after-id 42 --through-id 57 --apply

Copy that command to keep the original upper bound and conversion mode. An
explicit ``--settings`` or ``--pythonpath`` option is repeated in it
(as ``--settings=VALUE``).
The cursor excludes page 42 and includes page 57. Episodes added with higher
IDs wait for a new archive run. Skips, conflicts and failures all count toward
the limit. If the upper ID was deleted or supplied above the last episode,
the final continuation may find an empty range.

Keep the receipts even when the stage exits with an error. Inspect the
conflict and error IDs separately and use the existing repeatable
``--episode-id`` selector for a targeted preview. Follow the receipt's
recovery instructions for a committed revision or an unconfirmed publication.
An interruption before the stage completes produces no new continuation.
Inspect the last episode's revision if its receipt was interrupted, especially
before repeating a forced conversion. To resume, retain the printed upper
bound and use the last verified episode ID as the exclusive cursor.

Publish conflicts
-----------------

A Wagtail revision holds the whole page, so publishing a draft publishes every
pending edit in it. ``--publish`` therefore compares the draft with the live
page and publishes only when they differ in nothing but the conversion: the
``detail`` sections that the draft holds converted and the live page does not,
including corrections made to them during review.
This also covers a draft that converts a legacy sibling in a mixed live body.

If the draft also changes anything else — an ``overview`` edit, a new title, a
different cover image, a ``detail`` section that was edited but is not converted
yet — the episode is a *conflict*:

* nothing is published for that episode and the live page stays as it is;
* the pending edit is kept. When the conversion had not been applied yet, it is
  saved as a new draft revision on top of the pending edit; an existing
  conversion draft is left untouched;
* a pending edit in a ``detail`` section (also a section that was added,
  removed or swapped with another ``detail`` section), reported as ``also
  changes detail section``, is not converted at all: no revision is created. Once converted, the edit could not
  be told apart from a reviewed conversion and the next ``--publish`` would put
  it live. New block IDs alone are not an edit. With ``--force``, the sections
  that the command replaces from the legacy source are not compared, because
  the draft's version of them is not published;
* the report names the fields that differ, for example
  ``-> conflict: not published, the draft (revision 42) also changes title``;
* other episodes of the same run are still processed, the summary counts the
  conflicts and the command exits with an error that lists the affected slugs.

This applies in either order: an unrelated edit saved after ``--apply``, or
``--publish`` run for an episode that already had a pending draft. To resolve a
conflict, review the draft in the Wagtail admin and publish it there once the
other edits are meant to go live too.

``--apply`` does convert a pending ``detail`` edit, into a draft for review. A
later ``--publish`` treats that converted section as reviewed and publishes it
with the edit, so check such drafts before running it.

Edits made while the command runs
---------------------------------

A conversion is bound to the page state it was computed from. Right before the
command saves or publishes a revision it locks the page row and the rows of the
page's revisions, reads the episode again and compares it with that state: the
latest and the live revision, the publication flags and the content of the
draft and of the live page.

If the episode was edited, published, unpublished or deleted in the Wagtail
admin in between, even when only its ``detail`` section changed, or if somebody
is saving it at that very moment, the episode is an *edit conflict*:

* nothing is written: no revision is created and nothing is published. The
  editor's revision stays the latest one;
* the older conversion is neither merged into the newer content nor silently
  recomputed from it;
* the report says ``-> conflict: not converted, the episode changed while the
  command was running; nothing was written``;
* other episodes of the same run are still processed, the summary counts the
  episodes as ``changed during the run (conflict)`` and the command exits with
  an error that lists the affected slugs.

This holds for ``--apply``, ``--publish`` and ``--force``, and also when
``--publish`` only publishes an existing conversion draft. To resolve it, run
the command again for the listed slugs: it then starts from the current
content. If a listed slug is shared by several episodes, retry with
``--episode-id`` and the page ID from that episode's receipt line
(``pk=...``). A dry run takes no lock.

The command never waits for a lock. Wagtail locks the page row and its revision
rows in different orders depending on the action (overwriting a draft: revision,
then page; save and publish: page, then revisions), so a command that waited
for one while holding the other could deadlock with an editor, and PostgreSQL
would end the deadlock by aborting one of the two, possibly the editor's save.
The locks are therefore requested with ``NOWAIT``: when any of the rows is held
by somebody else, the episode is being saved right now and is reported as an
edit conflict. An editor save that starts while the command holds the locks
waits for the short moment in which the revision is written and then completes.

The locks cannot show a new revision that another database transaction has
inserted but not committed yet. Such a save completes afterwards and remains the
latest revision, so the edit is kept in that case as well.

An episode deleted after selection is reported as an edit conflict. The
remaining episodes still run.

Usage
-----

Dry run for everything (writes nothing)::

    uv run python manage.py convert_show_notes

Dry run for selected episodes::

    uv run python manage.py convert_show_notes --slug pytest --slug ansible

Create draft revisions (review in Wagtail before publishing)::

    uv run python manage.py convert_show_notes --slug pytest --apply

Convert and publish in one step::

    uv run python manage.py convert_show_notes --slug pytest --publish

Select episodes by page ID when a slug is shared by several podcasts::

    uv run python manage.py convert_show_notes --episode-id 42 --apply

Regenerate an existing draft after improving the converter::

    uv run python manage.py convert_show_notes --slug pytest --apply --force

Recommended procedure
---------------------

1. Take a database backup.
2. Run a full dry run and read the report. Confirm the before/after block types
   and review the warnings — warned sections are preserved as prose, not lost.
3. Convert a few episodes with ``--apply`` and review the draft revisions in
   Wagtail.
4. Publish the reviewed episodes (re-run with ``--publish`` for those slugs, or
   for their page IDs with ``--episode-id`` if the slugs are shared, or
   publish the drafts from the Wagtail admin). Episodes reported as a conflict
   are not published by the command; handle them in the Wagtail admin.
5. Repeat in batches. Because the command is idempotent, already-converted
   episodes are skipped automatically. Re-run the slugs reported as changed
   during the run (by page ID from the receipt line for a shared slug).

Implementation
--------------

* Command: ``python_podcast/pp/management/commands/convert_show_notes.py``
* Pure parser/converter (no DB access):
  ``python_podcast/pp/show_notes/converter.py``
* Tests: ``python_podcast/pp/tests/test_show_note_converter.py`` (parser) and
  ``python_podcast/pp/tests/test_convert_show_notes_command.py`` (command).

Archive memory
--------------

A full archive run captures the highest episode primary key at the start
and reads up to 20 episodes at a time in primary-key order. Each batch's
selection cursor closes before conversion begins. Episodes added above the
initial maximum are picked up on the next run. Per-episode locking and editor
conflict checks still apply.

Each episode's report prints its full ordered before/after block lists.
Only compact result records, including identities, the first warning and
revision IDs, are kept for the archive summary.

Forced source and progress receipts
-----------------------------------

``--force`` prefers a still-legacy live body. Otherwise it selects the newest
revision without structured notes in any detail by descending ``created_at`` and primary key, including
equal-timestamp histories. The receipt identifies that revision (or the live
page when there is no live revision) and the SHA-256 of canonical source-body
JSON (sorted keys, compact separators, UTF-8). Preserve this receipt with the
operator's command log; it identifies the input used, not a new publication.
Before writing, the command checks the selected historical revision and its
body digest again under the episode's revision locks. If the revision was
removed or its body changed, the command reports a conflict and leaves the
episode untouched.

Each episode's result is emitted immediately after its transaction finishes,
including the created revision ID. Run ``--apply`` and ``--publish`` with
autocommit enabled on the database Django routes episode writes to. Both refuse
to select episodes if that connection is inside a caller-owned transaction or
has autocommit disabled. Dry runs can run inside a transaction.
Selection, row locks, publication checks and commit tracking in write mode
use that same database. A rolled-back conversion is reported as a failure.

A handled per-episode exception reports the episode identity and exception
class without exception text. Independent later episodes continue.
If a callback raises after the episode's transaction commits, the
episode's report keeps its usual details (block lists, warnings, conflicts) and
adds the committed revision ID, the publication outcome and the failed follow-up.
Inspect the callbacks and recover the follow-up separately. The final summary
and nonzero exit identify failures, failed follow-ups and conflicts.
The write summary counts newly created revisions and revisions made live
separately. A new conversion published immediately counts in both totals. An
existing conversion draft made live counts only as published, and a new draft
saved despite a publish conflict counts only as created. These totals include
committed revisions whose post-commit follow-up failed.

After ``--publish``, the command checks whether the submitted revision is the
episode's current live revision, then checks that revision's Wagtail scheduling
marker if needed. The summary counts scheduled revisions separately.
If neither check confirms publication, the command reports
``publication unconfirmed`` with the revision ID and keeps the revision.
Other episodes still run, and the command exits nonzero. Check the listed
revisions in the Wagtail admin before retrying.

If writing or flushing an episode receipt to stdout fails, the command stops
and reports the last processed episode with its status, any associated revision
ID and its publication outcome (published, scheduled, unconfirmed, not published
because of a conflict, edit conflict or failed follow-up), the counts of
episodes processed and revisions created or published, and the failures and
conflicts of all processed episodes that the final summary would have listed.
Later episodes
in the requested scope remain unprocessed. If stdout fails during the final
summary, the diagnostic says that episode selection finished. Capture stderr
separately so this diagnostic can still be delivered if stdout fails.

If a database error interrupts episode selection, the diagnostic reports the
last processed episode (if any), counts of processed and failed episodes,
committed revision counts, and the failures and conflicts of the processed
episodes. The requested scope is incomplete. The selection
error has no episode receipt of its own, and the command exits without the
normal final summary. Retry the original scope once selection is working again.
For an archive stage that already printed its ``Archive range``, keep the
printed upper bound as ``--through-id`` and pass the last verified episode ID as
``--after-id`` (or the stage's own ``--after-id`` if no episode was processed)
instead of rerunning the first command, which would pick a new upper bound and,
with ``--force``, could create further revisions for episodes that already have
receipts. If the upper bound itself could not be read, no range was printed and
nothing was processed; retry the original invocation.

Pressing Ctrl-C during the batch reports settled progress to stderr and keeps
the interrupt exit status (130). If the current episode has no settled result,
the diagnostic names it as unconfirmed. Check its draft and live revisions
before retrying, since the interruption may have arrived after its commit.

There is no archive-wide rollback: earlier revisions remain committed.
Retrying a normal ``--apply`` skips already converted drafts. Forced retries
intentionally create new revisions. Process termination can prevent delivery
of the last receipt. PostgreSQL concurrency tests remain required for row locks.

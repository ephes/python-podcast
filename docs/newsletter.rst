Newsletter
==========

The site uses django-cast's newsletter (double opt-in, an unsubscribe link in every
mail, no tracking; see ``docs/features/newsletter.rst`` in django-cast). Listeners
get one mail per new episode of the podcast they subscribed to.

What this site adds
-------------------

* ``python_podcast/templates/cast/pp/_blog_header.html`` puts the signup form
  of the current podcast under the heading "Neue Folgen per Mail", with a short
  privacy note and a link to the "Newsletter" section of the privacy policy
  (``/datenschutzerklaerung/#newsletter``). The header is part of the full
  page and of the htmx paging partial, so paging keeps the form. While the
  newsletter is off, or when the podcast has view restrictions (django-cast's
  signup page answers 404 for those), ``pp_newsletter_signup_form`` renders
  nothing and the section is left out.
* ``python_podcast/templates/cast/pp/newsletter/base.html`` renders the
  signup, confirmation and unsubscribe pages in the pp layout (``noindex``).
  The pp layout declares the site language (``LANGUAGE_CODE``, ``de-DE``)
  for the whole site. The signup form, the page title and the page content
  carry the language of the template django-cast rendered
  (``cast/newsletter/<language>/``), so its English fallback for a language
  without templates is labelled ``en``. Django's own messages, such as form
  errors, follow the configured newsletter language (django-cast activates
  it), also on the English fallback pages.
  Other themes fall back to django-cast's standalone shell.
* ``CAST_NEWSLETTER_TASK_BACKEND = "cast_transcripts"`` (``config/settings/base.py``):
  confirmation mails and mailings run on the existing transcript worker
  (``python-podcast-db-worker``, ``db_worker --backend cast_transcripts``),
  which ops-control deploys and restarts with the site. Tests run the alias
  with the immediate backend.
* The privacy policy (``pages/dsgvo.html``) describes the stored data, the
  pending period (``CAST_NEWSLETTER_PENDING_DAYS``, 7 days, after which
  unconfirmed signups are deleted automatically) and the signup
  rate window (``CAST_NEWSLETTER_SIGNUP_RATE_WINDOW``, at most one hour);
  ``tests/test_newsletter.py`` fails if these defaults change.

Mail goes through the project's mail backend (Anymail's Mailgun backend,
``MAILGUN_API_URL`` pointing at the self-hosted mailgun-relay in production).
The signup rate limit uses the file-based cache, whose ``add`` is not atomic;
django-cast logs that the limit is best effort.

State
-----

The newsletter is **off** on staging and production ("Newsletter enabled" is
unticked in **Settings → Newsletter settings**). It stays off until a sender
address is allowed for the site in the mailgun-relay policy: turning it on
also enables the signup page, and every signup sends a real confirmation mail
from the configured sender. A signup-only mode without mail does not exist.

Turning it on
-------------

Per environment, staging first:

1. The relay policy (ops-control, ``allowed_from_addresses`` of the site's
   token) allows the chosen sender, and its domain has SPF and DKIM with
   ``List-Unsubscribe`` and ``List-Unsubscribe-Post`` among the signed
   headers. Production and staging use different senders.
2. The owners have checked the "Newsletter" section of the privacy policy,
   in particular whether it should name the mail delivery route. It does not
   yet mention what django-cast stores since ``cast.0100``: the wording of the
   signup form and of the confirmation page as proof of consent, and the
   voluntary answer to "Warum hast du dich angemeldet?". The link in a mail
   needs two clicks, not one; only the mail client's own button needs one.
3. The worker runs: ``systemctl status python-podcast-db-worker``.
4. ``python manage.py newsletter_cleanup`` runs at least daily on the host
   (for example a systemd timer from ops-control). django-cast deletes
   expired unconfirmed signups only on a later signup for the same podcast or
   through this command, and the privacy policy promises automatic deletion
   after the seven days. ops-control has no such timer yet.
5. Staging is a nightly copy of production, and its restore scrub
   (ops-control ``pyinfra_support/staging_copies.py``) empties only sessions
   and comment data. Before production has subscribers, the scrub also deletes
   the newsletter subscribers, issues and deliveries and turns
   ``cast_newslettersettings.enabled`` off; otherwise staging gets real
   addresses and production's enabled settings. ops-control has no such step
   yet.
6. In the Wagtail admin (**Settings → Newsletter settings**) set the sender,
   the imprint URL (``https://python-podcast.de/impressum/``), the privacy URL
   (``https://python-podcast.de/datenschutzerklaerung/#newsletter``), language
   ``de``, *Title, a short text and the link to the post* and
   *Only when an editor presses "Send newsletter"*. Then tick
   **Newsletter enabled**.
7. Sign up on ``/show/`` with an address you control and confirm it. Open an
   episode's **Newsletter** action and use **Send test mail** to check the
   sender and the ``List-Unsubscribe`` headers. The test mail's unsubscribe
   link carries a placeholder token and removes nothing.
8. On staging only, with your address as the only confirmed subscriber, use
   **Send newsletter** for one episode, follow the unsubscribe link in that
   mail and check that the address is gone from **Newsletter** in the menu of the editor.
   On production, check removal with the subscriber list after unsubscribing
   from the first real mailing.

To turn it off again, untick **Newsletter enabled**: the form disappears from
the show page and the signup page answers 404; links in mails already sent
keep working.

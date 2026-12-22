"""django-cast's newsletter in the pp theme: signup on the show page, confirmation and unsubscribe."""

import re

import pytest
from bs4 import BeautifulSoup
from cast import appsettings
from cast.models import Podcast
from cast.models.newsletter import NewsletterSettings, NewsletterSubscriber
from django.conf import settings as django_settings
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, Locale, Page, PageViewRestriction, Site

from python_podcast.users.tests.factories import UserFactory

ADDRESS = "listener@example.org"
HEADING = "Neue Folgen per Mail"


@pytest.fixture
def site(settings, monkeypatch):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    return Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)


@pytest.fixture
def owner():
    return UserFactory()


def add_show(site, owner, slug):
    return site.root_page.add_child(
        instance=Podcast(title=f"Show {slug}", slug=slug, template_base_dir="pp", owner=owner)
    )


@pytest.fixture
def show(site, owner):
    return add_show(site, owner, "show")


def enable_newsletter(site, **fields):
    newsletter_settings = NewsletterSettings.for_site(site)
    newsletter_settings.enabled = True
    newsletter_settings.from_email = "Python Podcast <newsletter@example.org>"
    for name, value in fields.items():
        setattr(newsletter_settings, name, value)
    newsletter_settings.save()
    return newsletter_settings


def newsletter_sections(response):
    return BeautifulSoup(response.content, "html.parser").select("section.pp-newsletter")


def test_newsletter_and_renditions_run_on_the_transcript_worker():
    # The deployed python-podcast-db-worker serves this alias; base settings give it a database queue.
    assert django_settings.CAST_NEWSLETTER_TASK_BACKEND == "cast_transcripts"
    assert django_settings.CAST_RENDITION_TASK_BACKEND == "cast_transcripts"
    assert "cast_transcripts" in django_settings.TASKS


@pytest.mark.django_db
def test_privacy_page_matches_the_newsletter_limits(client, site):
    # The privacy text names the pending period and the signup rate window.
    assert appsettings.CAST_NEWSLETTER_PENDING_DAYS == 7
    assert appsettings.CAST_NEWSLETTER_SIGNUP_RATE_WINDOW <= 3600
    response = client.get(reverse("dsgvo"))
    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.select_one("#newsletter").get_text() == "Newsletter"


@pytest.mark.django_db
def test_system_checks_accept_the_newsletter_task_backend():
    call_command("check", "--fail-level", "ERROR")


@pytest.mark.django_db
def test_show_page_has_no_signup_while_the_newsletter_is_off(client, show):
    response = client.get(show.url)
    assert response.status_code == 200
    assert newsletter_sections(response) == []
    assert HEADING not in response.text
    assert "cast-newsletter-form" not in response.text
    assert client.get(reverse("cast:newsletter-subscribe", kwargs={"slug": show.slug})).status_code == 404


@pytest.mark.django_db
def test_show_page_offers_the_signup_for_its_own_podcast(client, site, owner, show):
    other = add_show(site, owner, "other")
    enable_newsletter(site)

    for page in (show, other):
        for headers in ({}, {"HX-Request": "true", "HX-Target": "paging-area"}):
            response = client.get(page.url, headers=headers)
            assert response.status_code == 200
            # The htmx paging partial swaps #paging-area; it must keep the signup too.
            assert ("<html" in response.text) is not bool(headers)
            [section] = newsletter_sections(response)
            assert section.h2.get_text() == HEADING
            assert section.h2["lang"] == "de"
            [form] = section.select("form")
            assert form.parent["lang"] == "de"
            assert form["action"] == reverse("cast:newsletter-subscribe", kwargs={"slug": page.slug})
            assert form.select_one('input[name="csrfmiddlewaretoken"]') is not None
            privacy_link = section.select_one(".pp-newsletter-privacy a")
            assert privacy_link["href"] == reverse("dsgvo") + "#newsletter"


@pytest.mark.django_db
def test_signup_language_follows_the_rendered_templates(client, site, show):
    enable_newsletter(site, language="fr")
    response = client.get(show.url)
    [section] = newsletter_sections(response)
    form = section.select_one("form")
    # No French templates: django-cast renders the English form and lang says so.
    assert form.parent["lang"] == "en"
    assert form.button.get_text() == "Subscribe"
    assert section.h2["lang"] == "de"


@pytest.mark.django_db
def test_newsletter_page_labels_the_english_fallback(client, site, show):
    # Without French templates django-cast renders the English page with French active.
    enable_newsletter(site, language="fr")
    response = client.get(reverse("cast:newsletter-subscribe", kwargs={"slug": show.slug}))
    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.html["lang"] == "de-DE"
    assert soup.select_one("main section.cast-newsletter")["lang"] == "en"
    assert soup.title["lang"] == "en"
    assert soup.title.get_text().startswith("Newsletter")


@pytest.mark.django_db
def test_restricted_show_page_has_no_signup(client, site, show):
    # django-cast's signup page answers 404 for restricted podcasts, so the form must not point there.
    enable_newsletter(site)
    PageViewRestriction.objects.create(page=show, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(UserFactory())
    response = client.get(show.url)
    assert response.status_code == 200
    assert newsletter_sections(response) == []
    assert client.get(reverse("cast:newsletter-subscribe", kwargs={"slug": show.slug})).status_code == 404


@pytest.mark.django_db
def test_signup_confirmation_and_unsubscribe_in_the_pp_layout(client, site, show, django_capture_on_commit_callbacks):
    enable_newsletter(site)
    subscribe_url = reverse("cast:newsletter-subscribe", kwargs={"slug": show.slug})

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(subscribe_url, {"email": ADDRESS, "topic": ""})
    assert response.status_code == 200
    subscriber = NewsletterSubscriber.objects.get(blog=show, email=ADDRESS)
    assert subscriber.status == NewsletterSubscriber.Status.PENDING
    assert len(mail.outbox) == 1
    [message] = mail.outbox
    assert message.to == [ADDRESS]
    assert message.from_email == "Python Podcast <newsletter@example.org>"

    # Entering the address again within the resend interval sends no second mail.
    with django_capture_on_commit_callbacks(execute=True):
        client.post(subscribe_url, {"email": ADDRESS, "topic": ""})
    assert len(mail.outbox) == 1

    confirm_path = reverse("cast:newsletter-confirm", kwargs={"token": subscriber.token})
    assert re.search(rf"https?://testserver{re.escape(confirm_path)}", message.body)
    response = client.get(confirm_path)
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, "html.parser")
    # pp layout: the theme's navigation-assets marker, one main landmark, no indexing.
    assert soup.select_one('meta[name="cast-navigation-assets"]')["content"] == "pp-v2"
    assert len(soup.select("main")) == 1
    assert soup.select_one("main section.cast-newsletter form")["action"] == confirm_path
    assert [tag["content"] for tag in soup.head.select('meta[name="robots"]')] == ["noindex"]
    assert soup.title.get_text().startswith("Anmeldung bestätigen")
    assert soup.select_one("main section.cast-newsletter")["lang"] == "de"
    assert soup.html["lang"] == "de-DE"

    assert client.post(confirm_path).status_code == 200
    subscriber.refresh_from_db()
    assert subscriber.status == NewsletterSubscriber.Status.CONFIRMED

    unsubscribe_path = reverse("cast:newsletter-unsubscribe", kwargs={"token": subscriber.token})
    response = client.get(unsubscribe_path)
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, "html.parser")
    assert soup.select_one('meta[name="cast-navigation-assets"]')["content"] == "pp-v2"
    assert soup.select_one("main section.cast-newsletter form")["action"] == unsubscribe_path

    assert client.post(unsubscribe_path).status_code == 200
    assert not NewsletterSubscriber.objects.filter(pk=subscriber.pk).exists()
    assert len(mail.outbox) == 1

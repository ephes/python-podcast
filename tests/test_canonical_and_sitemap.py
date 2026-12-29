"""Canonical links of the pp and bootstrap5 themes and the sitemap (issue #27, docs/seo.rst).

bootstrap5 is the site's default theme, pp the python-podcast theme visitors can select.
"""

import json
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest
from bs4 import BeautifulSoup
from cast.models import Audio, Episode, Podcast, Post, Transcript
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, Locale, Page, PageViewRestriction, Site

from python_podcast.users.tests.factories import UserFactory

SITEMAP_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


@pytest.fixture
def site_root(db, settings, monkeypatch):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    tree_root = Page.get_first_root_node() or Page.add_root(title="Root")
    home = tree_root.add_child(instance=Page(title="Home", slug="home"))
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", port=80, root_page=home, is_default_site=True)
    return home


THEMES = pytest.mark.parametrize("theme", ["pp", "bootstrap5"])
THEMES_WITH_OWN_CANONICALS = pytest.mark.parametrize("theme", ["pp", "bootstrap5", "webcomponents"])


@pytest.fixture
def theme():
    return "pp"


@pytest.fixture
def show(site_root, theme):
    owner = UserFactory()
    show = site_root.add_child(instance=Podcast(title="Show", slug="show", template_base_dir=theme, owner=owner))
    return show


def canonicals(response):
    assert response.status_code == 200
    head = BeautifulSoup(response.content, "html.parser").head
    return [tag["href"] for tag in head.select('link[rel~="canonical"]')]


def robots(response):
    head = BeautifulSoup(response.content, "html.parser").head
    return [tag["content"] for tag in head.select('meta[name="robots"]')]


@THEMES
def test_post_without_episode_has_one_canonical(client, show):
    show.add_child(instance=Post(title="Ankündigung", slug="ankuendigung", owner=show.owner))

    response = client.get("/show/ankuendigung/", {"utm_source": "test"})

    assert canonicals(response) == ["http://testserver/show/ankuendigung/"]


@THEMES
def test_episode_has_one_canonical(client, show):
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=show.owner))

    assert canonicals(client.get("/show/folge/")) == ["http://testserver/show/folge/"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({}, "http://testserver/show/"),
        ({"page": "1"}, "http://testserver/show/"),
        ({"page": "2", "utm_source": "test"}, "http://testserver/show/?page=2"),
        ({"page": "3"}, "http://testserver/show/?page=3"),
        ({"page": "2", "tag_facets": "python"}, "http://testserver/show/"),
        ({"page": "2", "date_after": "2020-01-01"}, "http://testserver/show/"),
        ({"page": "2", "date_before": "2099-01-01"}, "http://testserver/show/"),
        ({"page": "2", "search": "Beitrag"}, "http://testserver/show/"),
        ({"page": "2", "date_after": "", "tag_facets": ""}, "http://testserver/show/"),
        ({"page": "2", "o": ","}, "http://testserver/show/"),
        ({"page": "2", "gclid": "x", "utm_medium": "mail"}, "http://testserver/show/?page=2"),
    ],
)
@THEMES_WITH_OWN_CANONICALS
def test_list_follow_up_pages_are_their_own_canonical(client, show, query, expected):
    for num in range(12):  # three pages of five posts
        post = show.add_child(instance=Post(title=f"Beitrag {num}", slug=f"beitrag-{num}", owner=show.owner))
        post.tags.add("python")
        post.save_revision().publish()

    assert canonicals(client.get("/show/", query)) == [expected]


@pytest.fixture
def episode_with_transcript(show, monkeypatch):
    collection = Collection.get_first_root_node()
    audio = Audio(user=show.owner, collection=collection, title="Audio", duration=timedelta(seconds=60))
    audio.save(duration=False, cache_file_sizes=False)
    # The public transcript storage is S3; keep the Podlove file in memory.
    monkeypatch.setattr(Transcript._meta.get_field("podlove"), "storage", InMemoryStorage())
    segments = {"transcripts": [{"start": "00:00:01.000", "speaker": "Jochen", "text": "Hallo"}]}
    transcript = Transcript(audio=audio)
    transcript.podlove.save("synthetic.json", ContentFile(json.dumps(segments)), save=False)
    transcript.save()
    episode = show.add_child(instance=Episode(title="Folge", slug="folge", owner=show.owner, podcast_audio=audio))
    return episode, transcript


@THEMES
def test_episode_transcript_points_to_itself(client, theme, episode_with_transcript):
    response = client.get("/show/folge/transcript/", {"utm_source": "test"})

    assert canonicals(response) == ["http://testserver/show/folge/transcript/"]
    assert robots(response) == (["index, follow"] if theme == "pp" else [])
    assert "Hallo" in response.content.decode()
    # The episode transcript describes itself with the episode (search description, then title).
    head = BeautifulSoup(response.content, "html.parser").head
    assert [tag["content"] for tag in head.select('meta[name="description"]')] == ["Folge"]


@THEMES
def test_episode_transcript_announces_the_podcast_feed_first(client, theme, episode_with_transcript):
    head = BeautifulSoup(client.get("/show/folge/transcript/").content, "html.parser").head
    alternates = [tag["href"] for tag in head.select('link[rel~="alternate"]')]
    assert alternates[0] == "http://testserver/show/feed/podcast/mp3/rss.xml"


@THEMES_WITH_OWN_CANONICALS
def test_transcript_canonical_names_the_site_host_on_alias_domains(client, settings, theme, episode_with_transcript):
    settings.ALLOWED_HOSTS = ["testserver", "alias.example"]

    response = client.get("/show/folge/transcript/", HTTP_HOST="alias.example")

    assert canonicals(response) == ["http://testserver/show/folge/transcript/"]
    assert canonicals(client.get("/show/folge/", HTTP_HOST="alias.example")) == ["http://testserver/show/folge/"]


@THEMES_WITH_OWN_CANONICALS
def test_transcript_without_episode_stays_out_of_the_index(client, theme, episode_with_transcript):
    _, transcript = episode_with_transcript

    # Without a post the site theme applies; select the theme for this request.
    response = client.get(f"/transcripts/html/{transcript.pk}/", {"theme": theme})

    assert canonicals(response) == []
    assert robots(response) == ["noindex, follow"]


@THEMES
def test_transcript_of_noindex_show_is_noindex(client, theme, show, episode_with_transcript):
    show.noindex = True
    show.save_revision().publish()

    response = client.get("/show/folge/transcript/")

    assert canonicals(response) == ["http://testserver/show/folge/transcript/"]
    assert robots(response) == (["noindex"] if theme == "bootstrap5" else ["noindex, follow"])


def sitemap_locations(client):
    response = client.get("/sitemap.xml")
    assert response.status_code == 200
    return {loc.text for loc in ET.fromstring(response.content).findall("sm:url/sm:loc", SITEMAP_NS)}


def test_sitemap_lists_only_indexable_live_pages(client, site_root, show):
    owner = show.owner
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=owner))
    show.add_child(instance=Post(title="Entwurf", slug="entwurf", owner=owner, live=False))
    private = show.add_child(instance=Post(title="Privat", slug="privat", owner=owner))
    PageViewRestriction.objects.create(page=private, restriction_type=PageViewRestriction.PASSWORD, password="x")
    archive = site_root.add_child(
        instance=Podcast(title="Archiv", slug="archiv", template_base_dir="pp", owner=owner, noindex=True)
    )
    archive.add_child(instance=Episode(title="Alt", slug="alt", owner=owner))
    # A sibling of the noindex show stays listed.
    site_root.add_child(instance=Podcast(title="Archiv 2", slug="archiv-2", template_base_dir="pp", owner=owner))
    # Unicode slugs are percent-encoded in the sitemap and still served by Wagtail.
    show.add_child(instance=Post(title="Über Python", slug="über-python", owner=owner))

    # The site root "/" redirects to /show/, so Wagtail never serves it.
    assert sitemap_locations(client) == {
        "http://testserver/show/",
        "http://testserver/show/folge/",
        "http://testserver/archiv-2/",
        "http://testserver/show/%C3%BCber-python/",
    }


@pytest.mark.parametrize("theme", ["bootstrap5", "webcomponents"])
def test_subscribe_page_has_one_canonical_on_the_site_host(client, settings, show):
    # pp has no subscribe page of its own; django-cast renders it in plain.
    settings.ALLOWED_HOSTS = ["testserver", "alias.example"]

    assert canonicals(client.get("/show/feed/", {"utm_source": "test"})) == ["http://testserver/show/feed/"]
    assert canonicals(client.get("/show/feed/", HTTP_HOST="alias.example")) == ["http://testserver/show/feed/"]

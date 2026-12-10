from datetime import timedelta
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from cast.models import Audio, Episode, Podcast
from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, Locale, Page, Site

from python_podcast.users.tests.factories import UserFactory


def test_podcast_feeds_omit_duplicated_itunes_summary():
    # <itunes:summary> repeated <description> and was 44% of the raw feed.
    assert settings.CAST_FEED_ITUNES_SUMMARY is False


@pytest.fixture
def show_with_audio(db, settings, monkeypatch):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)
    cache.clear()  # the feed views cache their responses

    owner = UserFactory()
    show = root.add_child(instance=Podcast(title="Show", slug="show", owner=owner))
    audio = Audio(
        user=owner, collection=Collection.get_first_root_node(), title="Audio", duration=timedelta(seconds=60)
    )
    for audio_format in ["mp3", "m4a"]:
        # The production audio storage is S3; keep the files in memory.
        monkeypatch.setattr(Audio._meta.get_field(audio_format), "storage", InMemoryStorage())
        getattr(audio, audio_format).save(f"folge.{audio_format}", ContentFile(b"audio"), save=False)
    audio.save(duration=False, cache_file_sizes=False)
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=owner, podcast_audio=audio))
    yield show
    cache.clear()


@pytest.mark.parametrize("theme", ["pp", "bootstrap5"])
def test_podcast_alternates_lead_to_feeds_with_enclosures(client, show_with_audio, theme):
    # Podcast apps given the site address take the first alternate link.
    show_with_audio.template_base_dir = theme
    show_with_audio.save()

    head = BeautifulSoup(client.get("/show/").content, "html.parser").head
    feed_urls = [tag["href"] for tag in head.select('link[rel~="alternate"][type="application/rss+xml"]')]
    assert feed_urls[:2] == [
        "http://testserver/show/feed/podcast/mp3/rss.xml",
        "http://testserver/show/feed/podcast/m4a/rss.xml",
    ]

    for audio_format, feed_url in zip(["mp3", "m4a"], feed_urls[:2], strict=True):
        response = client.get(feed_url)
        assert response.status_code == 200
        enclosures = ElementTree.fromstring(response.content).findall("./channel/item/enclosure")
        assert [enclosure.get("type") for enclosure in enclosures] == [Audio.mime_lookup[audio_format]]
        assert enclosures[0].get("url").endswith(f".{audio_format}")

    # The blog feed has no enclosures, so it comes after the podcast feeds.
    blog_feed = client.get(feed_urls[2])
    assert ElementTree.fromstring(blog_feed.content).findall("./channel/item/enclosure") == []

from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import patch
from xml.etree import ElementTree

import pytest
from cast.feeds import feed_cache_generation
from cast.models import Audio, Episode, Podcast
from cast.models.itunes import ItunesArtWork
from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.core.management import call_command
from django.core.management.base import CommandError
from django_vite.core.asset_loader import DjangoViteAssetLoader
from PIL import Image as PILImage
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.images.models import Image
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection, Locale, Page, Site

from python_podcast.users.tests.factories import UserFactory

PROBE = "cast.models.audio.Audio._get_audio_duration"


def image_bytes(width, height, image_format):
    buffer = BytesIO()
    PILImage.new("RGB", (width, height), "white").save(buffer, format=image_format)
    return buffer.getvalue()


def artwork(name="cover.jpg", width=1400, height=1400, image_format="JPEG"):
    art = ItunesArtWork()
    art.original.save(name, ContentFile(image_bytes(width, height, image_format)), save=False)
    art.save()
    return art


def make_audio(owner, *, duration=timedelta(minutes=61), formats=("mp3", "m4a"), content=b"audio"):
    audio = Audio(user=owner, collection=Collection.get_first_root_node(), title="Audio", duration=duration)
    for audio_format in formats:
        getattr(audio, audio_format).save(f"folge.{audio_format}", ContentFile(content), save=False)
    audio.save(duration=False, cache_file_sizes=False)
    return audio


@pytest.fixture
def show(db, monkeypatch):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)
    cache.clear()
    owner = UserFactory(first_name="Jochen", last_name="Wersdörfer")
    cover = Image.objects.create(title="Cover", file=get_test_image_file())
    podcast = root.add_child(
        instance=Podcast(
            title="Show", slug="show", owner=owner, author="Jochen", itunes_artwork=artwork(), cover_image=cover
        )
    )
    yield podcast
    cache.clear()


def add_episode(podcast, slug, audio, owner=None, **kwargs):
    return podcast.add_child(
        instance=Episode(title=slug, slug=slug, owner=owner or podcast.owner, podcast_audio=audio, **kwargs)
    )


def run(*args):
    out = StringIO()
    call_command("podcast_feed_check", *args, stdout=out)
    return out.getvalue()


def run_failing(*args):
    out = StringIO()
    with pytest.raises(CommandError) as excinfo:
        call_command("podcast_feed_check", *args, stdout=out)
    return out.getvalue(), str(excinfo.value)


def test_clean_feed_passes(show):
    add_episode(show, "pp-1", make_audio(show.owner))

    assert "Checked 1 podcast(s) and 1 feed episode(s): no problems." in run()


def test_missing_duration_is_reported_and_nothing_is_written(show):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)

    with patch(PROBE) as probe:
        out, error = run_failing()

    assert f"episode show/pp-72: audio {audio.pk} has no duration (empty itunes:duration)" in out
    assert error == "Checked 1 podcast(s) and 1 feed episode(s): 1 problem(s)."
    probe.assert_not_called()
    audio.refresh_from_db()
    assert audio.duration is None


def test_fill_missing_durations_is_a_dry_run_by_default(show):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)
    modified = audio.modified

    with patch(PROBE) as probe:
        out, _ = run_failing("--fill-missing-durations")

    assert f"audio {audio.pk} (Audio): would probe the duration (dry run, use --apply)" in out
    assert "has no duration" in out
    probe.assert_not_called()
    audio.refresh_from_db()
    assert (audio.duration, audio.modified) == (None, modified)


def test_apply_fills_the_duration_once_per_audio_and_the_feeds_show_it(show, client):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)
    add_episode(show, "pp-72-repeat", audio)
    complete = make_audio(show.owner)
    add_episode(show, "pp-71", complete)
    # A cached feed from before the fill must not outlive it.
    assert client.get("/show/feed/podcast/mp3/rss.xml").status_code == 200
    generation = feed_cache_generation()

    with patch(PROBE, return_value=timedelta(seconds=3725)) as probe:
        out = run("--fill-missing-durations", "--apply")

    probe.assert_called_once()
    assert f"audio {audio.pk} (Audio): stored duration 1:02:05" in out
    assert "Checked 1 podcast(s) and 3 feed episode(s): no problems." in out
    audio.refresh_from_db()
    assert audio.duration == timedelta(seconds=3725)
    assert feed_cache_generation() != generation
    for audio_format in ("mp3", "m4a"):
        feed = ElementTree.fromstring(client.get(f"/show/feed/podcast/{audio_format}/rss.xml").content)
        durations = [
            item.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration") for item in feed.iter("item")
        ]
        assert len(durations) == 3
        assert all(durations), durations


def test_apply_reports_a_failed_probe_and_writes_nothing(show):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)

    with patch(PROBE, side_effect=ValueError("Could not parse duration: N/A")):
        out, error = run_failing("--fill-missing-durations", "--apply")

    assert f"audio {audio.pk} (Audio): duration probe failed: Audio duration probing failed." in out
    assert "has no duration" in out
    assert error.endswith("2 problem(s).")
    audio.refresh_from_db()
    assert audio.duration is None


def test_apply_leaves_an_audio_changed_during_the_probe(show):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)

    def probe_while_an_editor_saves(url):
        Audio.objects.filter(pk=audio.pk).update(duration=timedelta(seconds=10))
        return timedelta(seconds=3725)

    with patch(PROBE, side_effect=probe_while_an_editor_saves):
        out, _ = run_failing("--fill-missing-durations", "--apply")

    assert f"audio {audio.pk} (Audio): changed meanwhile, duration left as is" in out
    assert "has no duration" in out
    audio.refresh_from_db()
    assert audio.duration == timedelta(seconds=10)


def test_apply_requires_fill_missing_durations(show):
    with pytest.raises(CommandError, match="--apply only works together with --fill-missing-durations"):
        call_command("podcast_feed_check", "--apply", stdout=StringIO())


def test_empty_enclosure_and_unreadable_file_are_reported(show):
    audio = make_audio(show.owner, content=b"")
    add_episode(show, "pp-1", audio)
    Audio.objects.filter(pk=audio.pk).update(m4a="cast_audio/gone.m4a")

    out, error = run_failing()

    assert "episode show/pp-1 [mp3]: enclosure length is 0" in out
    assert "episode show/pp-1 [m4a]: file cast_audio/gone.m4a cannot be read" in out
    assert error.endswith("2 problem(s).")


def test_cached_size_bound_to_the_file_name_is_used_without_storage(show):
    audio = make_audio(show.owner, formats=("mp3",))
    audio.data = {"size": {"mp3": 1234}, "size_file_names": {"mp3": audio.mp3.name}}
    audio.save(update_fields=["data"])
    add_episode(show, "pp-1", audio)

    with patch.object(InMemoryStorage, "size", side_effect=AssertionError("storage asked")):
        assert "no problems" in run()


def test_empty_authors_artwork_and_cover_are_reported(show):
    show.author = ""
    show.itunes_artwork = artwork("cover.webp", image_format="WEBP")
    show.cover_image = None
    show.save()
    add_episode(show, "pp-1", make_audio(show.owner), owner=UserFactory(username="nameless"))

    out, error = run_failing()

    assert "podcast show: author is empty (channel itunes:author)" in out
    assert "podcast show: iTunes artwork cast_images/itunes_artwork/cover" in out
    assert ".webp is .webp, not JPEG/PNG" in out
    assert "episode show/pp-1: item author is empty (owner without first and last name)" in out
    assert "episode show/pp-1: no cover image (neither episode nor podcast)" in out
    assert error.endswith("4 problem(s).")


@pytest.mark.parametrize(
    ("art", "expected"),
    [
        (None, "iTunes artwork is missing"),
        (dict(width=1400, height=1500), "iTunes artwork is 1400x1500, not a square of 1400 to 3000 pixels"),
        (dict(width=1000, height=1000), "iTunes artwork is 1000x1000, not a square of 1400 to 3000 pixels"),
    ],
)
def test_artwork_requirements(show, art, expected):
    show.itunes_artwork = None if art is None else artwork(**art)
    show.save()

    out, _ = run_failing()

    assert f"podcast show: {expected}" in out


def test_only_feed_episodes_and_the_selected_podcast_are_checked(show):
    add_episode(show, "draft", make_audio(show.owner, duration=None)).unpublish()
    add_episode(show, "no-audio", None)
    other = show.get_parent().add_child(instance=Podcast(title="Other", slug="other", owner=show.owner))
    add_episode(other, "other-1", make_audio(show.owner, duration=None))

    assert "Checked 1 podcast(s) and 0 feed episode(s): no problems." in run("--podcast", "show")
    with pytest.raises(CommandError, match="No live podcast with slug 'missing'"):
        run("--podcast", "missing")

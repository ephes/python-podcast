import zlib
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree

import pytest
from cast.feeds import feed_cache_generation
from cast.models import Audio, Episode, Podcast
from cast.models.itunes import ItunesArtWork
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import InMemoryStorage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError
from django_vite.core.asset_loader import DjangoViteAssetLoader
from PIL import Image as PILImage
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.images.models import Image
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection, Locale, Page, PageViewRestriction, Site

from python_podcast.pp.management.commands import podcast_feed_check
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
def show(db, monkeypatch, settings):
    # Most tests check data, not django-cast's default feed repository, which
    # renders every item author empty (test_default_repository_...).
    settings.CAST_REPOSITORY = "django"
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


def test_apply_fills_the_duration_once_per_audio_and_the_feeds_show_it(
    show, client, django_capture_on_commit_callbacks
):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "pp-72", audio)
    add_episode(show, "pp-72-repeat", audio)
    complete = make_audio(show.owner)
    add_episode(show, "pp-71", complete)
    # A cached feed from before the fill must not outlive it.
    assert client.get("/show/feed/podcast/mp3/rss.xml").status_code == 200
    generation = feed_cache_generation()

    with django_capture_on_commit_callbacks(execute=True), patch(PROBE, return_value=timedelta(seconds=3725)) as probe:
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
        out = run("--fill-missing-durations", "--apply")

    assert f"audio {audio.pk} (Audio): changed meanwhile, duration left as is" in out
    assert "no problems" in out  # the final check sees the editor's duration
    audio.refresh_from_db()
    assert audio.duration == timedelta(seconds=10)


def test_each_stored_duration_retires_the_feed_cache_even_if_a_later_write_fails(
    show, django_capture_on_commit_callbacks
):
    first = make_audio(show.owner, duration=None)
    second = make_audio(show.owner, duration=None)
    add_episode(show, "pp-2", second)
    add_episode(show, "pp-1", first)
    save = Audio.save
    saved = []

    def save_once(audio, *args, **kwargs):
        if saved:
            raise DatabaseError("connection lost")
        saved.append(audio.pk)
        return save(audio, *args, **kwargs)

    with (
        django_capture_on_commit_callbacks() as callbacks,
        patch(PROBE, return_value=timedelta(seconds=60)),
        patch.object(Audio, "save", save_once),
        pytest.raises(DatabaseError),
    ):
        call_command("podcast_feed_check", "--fill-missing-durations", "--apply", stdout=StringIO())

    assert len(saved) == 1
    assert [callback.__name__ for callback in callbacks] == ["rotate_feed_cache_generation"]


def test_a_skipped_write_checks_the_audio_as_stored_now(show):
    audio = make_audio(show.owner, duration=None, formats=("mp3",))
    add_episode(show, "pp-72", audio)

    def probe_while_an_editor_replaces_the_file(url):
        Audio.objects.filter(pk=audio.pk).update(duration=timedelta(seconds=10), mp3="cast_audio/gone.mp3")
        return timedelta(seconds=3725)

    with patch(PROBE, side_effect=probe_while_an_editor_replaces_the_file):
        out, _ = run_failing("--fill-missing-durations", "--apply")

    assert "changed meanwhile, duration left as is" in out
    assert "episode show/pp-72 [mp3]: file cast_audio/gone.mp3 cannot be read" in out
    assert "has no duration" not in out


def test_apply_reports_a_storage_error_of_the_probe_and_continues(show):
    audio = make_audio(show.owner, duration=None, formats=("mp3",))
    add_episode(show, "pp-72", audio)

    with patch.object(InMemoryStorage, "url", side_effect=RuntimeError("no url")), patch(PROBE) as probe:
        out, error = run_failing("--fill-missing-durations", "--apply")

    probe.assert_not_called()
    assert f"audio {audio.pk} (Audio): duration probe failed: no url" in out
    assert "episode show/pp-72 [mp3]: enclosure has no URL" in out
    assert error.endswith("3 problem(s).")


def test_default_repository_renders_every_item_author_empty(show, client, settings):
    settings.CAST_REPOSITORY = "default"
    for number in range(1, 5):
        add_episode(show, f"pp-{number}", make_audio(show.owner))

    out, error = run_failing()

    assert (
        "podcast show: item itunes:author is empty in 4 of 4 episodes "
        "(django-cast's default feed repository keeps only the owner's username): pp-4, pp-3, pp-2, ..."
    ) in out
    assert error.endswith("1 problem(s).")
    # The feed the check mirrors.
    feed = ElementTree.fromstring(client.get("/show/feed/podcast/mp3/rss.xml").content)
    authors = [item.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}author") for item in feed.iter("item")]
    assert authors == [""] * 4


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


def test_a_storage_error_is_reported_per_file(show):
    add_episode(show, "pp-1", make_audio(show.owner, formats=("mp3",)))

    with patch.object(InMemoryStorage, "size", side_effect=RuntimeError("HeadObject 403")):
        out, error = run_failing()

    assert "episode show/pp-1 [mp3]: file cast_audio/folge" in out
    assert error.endswith("1 problem(s).")


def test_cached_size_bound_to_the_file_name_is_used_without_storage(show):
    audio = make_audio(show.owner, formats=("mp3",))
    audio.data = {"size": {"mp3": 1234}, "size_file_names": {"mp3": audio.mp3.name}}
    audio.save(update_fields=["data"])
    add_episode(show, "pp-1", audio)

    with patch.object(InMemoryStorage, "size", side_effect=AssertionError("storage asked")):
        assert "no problems" in run()


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        (100, "cached 120 bytes, storage 100 bytes"),
        (120, None),
        (FileNotFoundError(), "file episode.mp3 is missing"),
        (PermissionError(), "size unavailable for file episode.mp3"),
        (None, "size unavailable for file episode.mp3"),
    ],
)
def test_enclosure_size_metadata_only(metadata, expected):
    audio = Audio(
        collection_id=1, mp3="episode.mp3", data={"size": {"mp3": 120}, "size_file_names": {"mp3": "episode.mp3"}}
    )
    storage = audio.mp3.storage = MagicMock()
    storage.size.side_effect = [metadata]
    verified = {}
    for _ in range(2):
        result = podcast_feed_check._enclosure_size_problem(audio, "mp3", verified)
        if expected is None:
            assert result is None
        else:
            assert expected in result
    storage.size.assert_called_once_with("episode.mp3")
    storage.open.assert_not_called()


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        (100, "cached 120 bytes, storage 100 bytes"),
        (120, None),
        (FileNotFoundError(), "is missing"),
        (PermissionError(), "size unavailable"),
    ],
)
def test_verify_enclosure_sizes_on_selected_show(show, other_site_show, metadata, expected):
    audio = make_audio(show.owner, formats=("mp3",))
    data = {"size": {"mp3": 120}, "size_file_names": {"mp3": audio.mp3.name}}
    Audio.objects.filter(pk=audio.pk).update(data=data)
    for slug in ("first", "repeat"):
        add_episode(show, slug, audio)
    add_episode(other_site_show, "excluded", make_audio(show.owner))
    args = ("--verify-enclosure-sizes", "--podcast-id", str(show.pk))
    with patch.object(InMemoryStorage, "size", side_effect=[metadata]) as size:
        if expected is None:
            assert "Checked 1 podcast(s) and 2 feed episode(s): no problems." in run(*args)
        else:
            out, error = run_failing(*args)
            for slug in ("first", "repeat"):
                assert any(f"episode show/{slug} [mp3]" in line and expected in line for line in out.splitlines())
            assert error.endswith("2 problem(s).")
    size.assert_called_once_with(audio.mp3.name)
    audio.refresh_from_db()
    assert audio.data == data


def test_verify_enclosure_sizes_refuses_apply():
    with pytest.raises(CommandError, match="read-only"):
        run("--verify-enclosure-sizes", "--fill-missing-durations", "--apply")


def test_empty_authors_artwork_and_cover_are_reported(show):
    show.author = ""
    show.itunes_artwork = artwork("cover.webp", image_format="WEBP")
    show.cover_image = None
    show.save()
    add_episode(show, "pp-1", make_audio(show.owner), owner=UserFactory(username="nameless"))

    out, error = run_failing()

    assert "podcast show: author is empty (channel itunes:author)" in out
    assert "podcast show: iTunes artwork cast_images/itunes_artwork/cover" in out
    assert ".webp is not JPEG/PNG" in out
    assert (
        "podcast show: item itunes:author is empty in 1 of 1 episodes "
        "(owner missing or without first and last name): pp-1"
    ) in out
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


@pytest.mark.parametrize("image_format", ["JPEG", "PNG"])
def test_deep_artwork_decodes_only_complete_images(image_format):
    data = image_bytes(1400, 1400, image_format)
    inspect = podcast_feed_check._inspect_artwork
    assert inspect(BytesIO(data), "cover", deep=False) is None
    assert inspect(BytesIO(data), "cover", deep=True) is None
    truncated = data[: len(data) // 2]
    assert inspect(BytesIO(truncated), "cover", deep=False) is None
    assert "damaged" in inspect(BytesIO(truncated), "cover", deep=True)


def test_deep_artwork_checks_dimensions_before_decoding():
    data = image_bytes(1400, 1000, "JPEG")
    assert "1400x1000" in podcast_feed_check._inspect_artwork(BytesIO(data[: len(data) // 2]), "cover", deep=True)


def test_deep_artwork_bounds_storage_reads(monkeypatch):
    storage = InMemoryStorage()
    name = storage.save("cover", ContentFile(b"12345"))
    monkeypatch.setattr(podcast_feed_check, "ARTWORK_MAX_BYTES", 4)
    check = podcast_feed_check._check_stored_artwork
    with patch.object(storage, "open", side_effect=AssertionError):
        assert "4-byte read limit" in check(storage, name, deep=True)
    with patch.object(storage, "size", return_value=4):  # stale storage metadata
        assert "4-byte read limit" in check(storage, name, deep=True)


def test_deep_artwork_checks_png_integrity():
    data = image_bytes(1400, 1400, "PNG")
    idat = data.index(b"IDAT")
    length_offset = idat - 4
    checksum = idat + 4 + int.from_bytes(data[length_offset:idat], "big")
    bad_crc = bytearray(data)
    bad_crc[checksum] ^= 1
    for damaged in (bad_crc, data[:-12], data[:-1]):
        assert "damaged" in podcast_feed_check._inspect_artwork(BytesIO(damaged), "cover", deep=True)


def test_deep_artwork_requires_png_palette_for_indexed_color():
    buffer = BytesIO()
    PILImage.new("P", (1400, 1400), 1).save(buffer, format="PNG")
    data = buffer.getvalue()
    inspect = podcast_feed_check._inspect_artwork
    assert inspect(BytesIO(data), "cover", deep=True) is None
    plte = data.index(b"PLTE") - 4
    length = int.from_bytes(data[plte:][:4], "big")
    end = plte + 12 + length
    assert "damaged" in inspect(BytesIO(data[:plte] + data[end:]), "cover", deep=True)
    for palette in (b"", b"\xff\x00", bytes(3 * 257)):
        chunk = len(palette).to_bytes(4, "big") + b"PLTE" + palette
        chunk += zlib.crc32(b"PLTE" + palette).to_bytes(4, "big")
        assert "damaged" in inspect(BytesIO(data[:plte] + chunk + data[end:]), "cover", deep=True)


def test_deep_artwork_detects_incomplete_png_zlib_stream():
    data = image_bytes(1400, 1400, "PNG")
    idat = data.index(b"IDAT")
    offset = idat - 4
    length = int.from_bytes(data[offset:idat], "big")
    next_chunk = idat + 8 + length
    assert data.startswith(b"IEND", next_chunk + 4)
    # Remove the zlib trailer but give the shortened IDAT a matching length and CRC.
    end = idat + length
    chunk = data[idat:end]
    crc = zlib.crc32(chunk).to_bytes(4, "big")
    damaged = data[:offset] + (length - 4).to_bytes(4, "big") + chunk + crc + data[next_chunk:]
    assert "damaged" in podcast_feed_check._inspect_artwork(BytesIO(damaged), "cover", deep=True)


@pytest.mark.parametrize("interlaced", [False, True])
def test_deep_artwork_requires_exact_png_pixel_stream(interlaced):
    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload)
        return len(payload).to_bytes(4, "big") + kind + payload + crc.to_bytes(4, "big")

    # A 1401px 1-bit scanline is padded to a byte in each Adam7 pass separately.
    side = 1401
    header = side.to_bytes(4, "big") * 2 + bytes([1, 0, 0, 0, interlaced])
    passes = [(1401, 1401)]
    if interlaced:
        passes = [(176, 176), (175, 176), (351, 175), (350, 351), (701, 350), (700, 701), (1401, 700)]
    size = sum(rows * (1 + (columns + 7) // 8) for columns, rows in passes)
    for delta in (0, -177, 177):
        data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
        data += chunk(b"IDAT", zlib.compress(bytes(size + delta))) + chunk(b"IEND", b"")
        result = podcast_feed_check._inspect_artwork(BytesIO(data), "cover", deep=True)
        if delta:
            assert "damaged" in result
        else:
            assert result is None


def test_deep_artwork_verifies_large_png_chunks_in_bounded_blocks(monkeypatch):
    width = 1400
    data = image_bytes(width, width, "PNG")
    # Replace the small IDAT with one uncompressed chunk larger than the read budget.
    start = data.index(b"IDAT") - 4
    pixels = bytes(width * (1 + 3 * width))
    payload = zlib.compress(pixels, level=0)
    chunk = b"IDAT" + payload
    data = data[:start] + len(payload).to_bytes(4, "big") + chunk + zlib.crc32(chunk).to_bytes(4, "big") + data[-12:]

    class BoundedReads(BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 65536
            return super().read(size)

    inflater = zlib.decompressobj()
    original_decompress = inflater.decompress

    class BoundedInflate:
        def decompress(self, block, max_length):
            assert 0 < max_length <= 65536
            return original_decompress(block, max_length)

        def __getattr__(self, attr):
            return getattr(inflater, attr)

    monkeypatch.setattr(zlib, "decompressobj", BoundedInflate)
    podcast_feed_check._verify_png(BoundedReads(data), width, width)


def test_deep_artwork_reports_animated_png():
    buffer = BytesIO()
    first = PILImage.new("RGB", (1400, 1400), "white")
    second = PILImage.new("RGB", (1400, 1400), "black")
    first.save(buffer, format="PNG", save_all=True, append_images=[second])
    assert "animated" in podcast_feed_check._inspect_artwork(buffer, "cover", deep=True)


def test_deep_artwork_limits_s3_get_after_size_check(monkeypatch):
    monkeypatch.setattr(podcast_feed_check, "ARTWORK_MAX_BYTES", 4)
    storage = MagicMock()
    storage.size.return_value = 4
    file = MagicMock(spec=podcast_feed_check.S3File)
    storage.open.return_value.__enter__.return_value = file
    body = BytesIO(b"12345")
    file.obj = MagicMock()
    file.obj.get.return_value = {"Body": body, "ContentLength": 5}
    assert "4-byte read limit" in podcast_feed_check._check_stored_artwork(storage, "cover", deep=True)
    file.obj.get.assert_called_once_with(Range="bytes=0-4")
    assert body.closed

    data = image_bytes(1400, 1400, "JPEG")
    monkeypatch.setattr(podcast_feed_check, "ARTWORK_MAX_BYTES", len(data) + 10)
    body = BytesIO(data)
    file.obj.get.return_value = {"Body": body, "ContentLength": len(data) + 1}
    with pytest.raises(OSError, match="Incomplete S3 response"):
        podcast_feed_check._check_stored_artwork(storage, "cover", deep=True)
    assert body.closed


def test_deep_artwork_command_reports_truncated_cover(show):
    original = show.itunes_artwork.original
    data = image_bytes(1400, 1400, "JPEG")
    original.storage.delete(original.name)
    original.storage.save(original.name, ContentFile(data[: len(data) // 2]))
    assert "no problems" in run()
    out, _ = run_failing("--deep-artwork")
    assert "damaged" in out
    original.storage.delete(original.name)
    out, _ = run_failing("--deep-artwork")
    assert "cannot be read" in out


def test_artwork_format_comes_from_the_image_not_the_file_name(show):
    show.itunes_artwork = artwork("cover.jpg", image_format="WEBP")
    show.save()

    out, _ = run_failing()

    assert ".jpg is not JPEG/PNG" in out


def test_an_artwork_whose_file_is_gone_is_reported(show):
    art = show.itunes_artwork
    ItunesArtWork.objects.filter(pk=art.pk).update(original_width=None, original_height=None)
    art.original.storage.delete(art.original.name)

    out, _ = run_failing()

    assert f"podcast show: iTunes artwork {art.pk} cannot be read" in out


def test_restricted_podcasts_are_skipped_like_their_feeds(show, client):
    PageViewRestriction.objects.create(page=show, restriction_type=PageViewRestriction.PASSWORD, password="x")
    show.author = ""
    show.save()

    assert client.get("/show/feed/podcast/mp3/rss.xml").status_code == 404
    assert "Checked 0 podcast(s) and 0 feed episode(s): no problems." in run()


def test_only_feed_episodes_and_the_selected_podcast_are_checked(show):
    add_episode(show, "draft", make_audio(show.owner, duration=None)).unpublish()
    add_episode(show, "no-audio", None)
    add_episode(show, "no-files", make_audio(show.owner, duration=None, formats=()))
    other = show.get_parent().add_child(instance=Podcast(title="Other", slug="other", owner=show.owner))
    add_episode(other, "other-1", make_audio(show.owner, duration=None))

    assert "Checked 1 podcast(s) and 0 feed episode(s): no problems." in run("--podcast", "show")
    with pytest.raises(CommandError, match="No live podcast with slug 'missing'"):
        run("--podcast", "missing")


@pytest.fixture
def other_site_show(show):
    root = show.get_parent().add_child(instance=Page(title="Second site", slug="second-site"))
    Site.objects.create(hostname="second.example", root_page=root)
    return root.add_child(
        instance=Podcast(
            title="Second show",
            slug=show.slug,
            owner=show.owner,
            author="Author",
            cover_image=show.cover_image,
            itunes_artwork=show.itunes_artwork,
        )
    )


def test_ambiguous_slug_stops_before_media_checks(show, other_site_show):
    audio = make_audio(show.owner, duration=None)
    add_episode(show, "first", audio)
    with patch(PROBE) as probe, patch.object(InMemoryStorage, "open") as media_open:
        out, error = run_failing("--podcast", show.slug, "--fill-missing-durations", "--apply")

    assert out == ""
    assert f"--podcast-id. Page IDs: {show.pk}, {other_site_show.pk}." in error
    probe.assert_not_called()
    media_open.assert_not_called()
    audio.refresh_from_db()
    assert audio.duration is None


def test_page_id_scopes_check_preview_and_repair(show, other_site_show):
    first = make_audio(show.owner, duration=None)
    second = make_audio(show.owner, duration=None)
    add_episode(show, "first", first)
    add_episode(other_site_show, "second", second)
    select = ("--podcast-id", str(other_site_show.pk))

    with patch(PROBE, return_value=timedelta(seconds=30)) as probe:
        out, error = run_failing(*select)
        assert "episode show/second" in out and "episode show/first" not in out
        assert "Checked 1 podcast(s) and 1 feed episode(s)" in error
        out, _ = run_failing(*select, "--fill-missing-durations")
        assert f"audio {second.pk} (Audio): would probe" in out and "episode show/first" not in out
        probe.assert_not_called()
        assert "no problems" in run(*select, "--fill-missing-durations", "--apply")
        probe.assert_called_once()

    first.refresh_from_db()
    second.refresh_from_db()
    assert first.duration is None
    assert second.duration == timedelta(seconds=30)


@pytest.mark.parametrize("visibility", ["restricted", "draft"])
def test_hidden_matches_are_ineligible_for_both_selectors(show, other_site_show, visibility):
    if visibility == "restricted":
        PageViewRestriction.objects.create(
            page=other_site_show.get_parent(), restriction_type=PageViewRestriction.LOGIN
        )
    else:
        other_site_show.unpublish()
    assert "Checked 1 podcast(s)" in run("--podcast", show.slug)
    out, error = run_failing("--podcast-id", str(other_site_show.pk), "--fill-missing-durations", "--apply")
    assert out == ""
    assert "No public live podcast" in error

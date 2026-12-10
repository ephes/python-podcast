"""Check the podcast feeds' episode data and optionally fill missing durations.

The check reads the same podcasts and episodes the podcast feeds list (live and
without a view restriction; episodes need an audio with at least one file) and reports, per podcast
and episode:

* a missing duration, which renders as an empty ``<itunes:duration>`` in every
  audio feed and as ``"duration": null`` in the player,
* per audio format, an enclosure without URL or with a size of 0 (or a file the
  storage cannot read), which renders as ``length="0"``,
* an empty ``<itunes:author>``: the podcast's author, and per podcast the
  episodes whose item author renders empty (django-cast renders the owner's
  full name; its default feed repository rebuilds the owner from the username
  alone, so there every item author is empty),
* the podcast's iTunes artwork: missing, not JPEG or PNG, or not a square of
  1400 to 3000 pixels (Apple's requirements; format and size come from the
  image header; --deep-artwork also decodes the pixels),
* a missing cover image (the episode has none and the podcast neither).

It exits with an error when it finds a problem. It never writes, except with
``--fill-missing-durations --apply``: then it runs django-cast's duration probe
(ffprobe on the stored file) for each audio of the checked episodes whose
duration is empty and stores the result, unless the audio was edited during the probe. Each
stored duration retires the cached feed responses. Without ``--apply`` that
option only lists the audios it would probe.

File sizes come from the size cache django-cast keeps in ``Audio.data`` when it
is bound to the current file name; otherwise the storage is asked, without
storing the answer. With --verify-enclosure-sizes, compare cached sizes with
current storage metadata for each distinct enclosure.
"""

from __future__ import annotations

import zlib
from contextlib import closing
from dataclasses import dataclass
from io import BytesIO
from typing import Any, BinaryIO

from cast import appsettings as cast_settings
from cast.blog_index import public_posts
from cast.feeds import rotate_feed_cache_generation
from cast.models import Audio, Episode, Podcast
from cast.models.itunes import ItunesArtWork
from django.contrib.auth import get_user_model
from django.core.files.storage import Storage
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from storages.backends.s3 import S3File

ARTWORK_FORMATS = frozenset({"JPEG", "PNG"})
ARTWORK_MIN_PIXELS = 1400
ARTWORK_MAX_PIXELS = 3000
ARTWORK_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class Problem:
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"


def _cached_size(audio: Audio, audio_format: str, file_name: str) -> int | None:
    data = audio.data if isinstance(audio.data, dict) else {}
    sizes, names = data.get("size"), data.get("size_file_names")
    if not isinstance(sizes, dict) or not isinstance(names, dict) or names.get(audio_format) != file_name:
        return None
    size = sizes.get(audio_format)
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return None


# One result per storage object for the duration of a verification run.
SizeResults = dict[tuple[Storage, str], int | str]


def _storage_size(storage: Storage, name: str) -> int | str:
    try:
        size = storage.size(name)
    except FileNotFoundError:
        return f"file {name} is missing"
    except Exception:  # Includes backend-specific storage exceptions.
        size = None
    if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
        return size
    return f"size unavailable for file {name}"


def _enclosure_size_problem(audio: Audio, audio_format: str, verified: SizeResults | None) -> str | None:
    field = getattr(audio, audio_format)
    cached = _cached_size(audio, audio_format, field.name)
    if verified is None:
        try:
            size = cached if cached is not None else field.size
        except Exception:
            size = None
        if size is None:
            return f"file {field.name} cannot be read"
    else:
        key = (field.storage, field.name)
        if key not in verified:
            verified[key] = _storage_size(*key)
        size = verified[key]
        if isinstance(size, str):
            return size
        if cached is not None and size != cached:
            return f"enclosure size mismatch for {field.name}: cached {cached} bytes, storage {size} bytes"
    return "enclosure length is 0" if size == 0 else None


def _audio_files(audio: Audio) -> dict[str, str]:
    return {audio_format: getattr(audio, audio_format).name or "" for audio_format in Audio.audio_formats}


# PNG's Adam7 pass geometry: first column, first row, column stride, row stride.
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def _png_pixel_bytes(width: int, height: int, header: bytes) -> int:
    depth, color, _, _, interlaced = header[8:]
    bits = depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    size = 0
    for x, y, dx, dy in _ADAM7 if interlaced else ((0, 0, 1, 1),):
        columns = len(range(x, width, dx))
        rows = len(range(y, height, dy))
        size += rows * (1 + (columns * bits + 7) // 8)  # filter byte and packed samples
    return size


def _verify_png(file: BinaryIO, width: int, height: int) -> None:
    # Pillow load() tolerates incomplete pixel streams. Verify the bounded in-memory
    # input chunk by chunk before allocating the decoded image.
    file.seek(16)  # Pillow opened the first IHDR and checked its CRC.
    ihdr = file.read(13)
    remaining = _png_pixel_bytes(width, height, ihdr)
    depth, color = ihdr[8], ihdr[9]
    needs_palette = color == 3  # indexed color: PLTE must precede the pixel data
    file.seek(4, 1)
    inflater = zlib.decompressobj()
    while header := file.read(8):
        length = int.from_bytes(header[:4], "big")
        kind = header[4:]
        checksum = zlib.crc32(kind)
        if kind == b"PLTE":
            if color == 3 and not (0 < length <= 3 * 2**depth and length % 3 == 0):
                raise ValueError("Invalid PNG palette")
            needs_palette = False
        elif kind == b"IDAT" and needs_palette:
            raise ValueError("Missing PNG palette")
        left = length
        while left:
            block = file.read(min(left, 65536))
            if not block:
                raise ValueError("Truncated PNG chunk")
            left -= len(block)
            checksum = zlib.crc32(block, checksum)
            if kind == b"IDAT":
                while block and not inflater.eof:
                    remaining -= len(inflater.decompress(block, min(65536, remaining + 1)))
                    if remaining < 0:
                        raise ValueError("Excess PNG pixel data")
                    block = inflater.unconsumed_tail
        if file.read(4) != checksum.to_bytes(4, "big"):
            raise ValueError("Invalid PNG checksum")
        if kind == b"IHDR":
            raise ValueError("Duplicate PNG header")
        if kind == b"IEND":
            if length or remaining or not inflater.eof:
                raise ValueError("Incomplete PNG")
            return
    raise ValueError("Missing PNG end chunk")


def _inspect_artwork(file: BinaryIO, name: str, *, deep: bool) -> str | None:
    try:
        # Restrict plugins before opening: some other formats allocate a canvas on open.
        with PILImage.open(file, formats=sorted(ARTWORK_FORMATS)) as image:
            if image.format not in ARTWORK_FORMATS:  # the JPEG plugin also returns MPO
                return f"iTunes artwork {name} is not JPEG/PNG"
            width, height = image.size
            if width != height or not ARTWORK_MIN_PIXELS <= width <= ARTWORK_MAX_PIXELS:
                return (
                    f"iTunes artwork is {width}x{height}, not a square of "
                    f"{ARTWORK_MIN_PIXELS} to {ARTWORK_MAX_PIXELS} pixels"
                )
            if deep:
                if getattr(image, "is_animated", False):
                    return f"iTunes artwork {name} is animated; use a single-frame cover"
                if image.format == "PNG":
                    _verify_png(file, width, height)
                image.load()
    except UnidentifiedImageError:
        return f"iTunes artwork {name} is not JPEG/PNG"
    except Exception:
        if deep:  # All storage I/O finished before decoding the in-memory file.
            return f"iTunes artwork {name} is damaged or cannot be decoded"
        raise
    return None


def _check_stored_artwork(storage: Storage, name: str, *, deep: bool) -> str | None:
    if not deep:
        with storage.open(name, "rb") as file:
            return _inspect_artwork(file, name, deep=False)

    limit_message = f"iTunes artwork {name} exceeds the {ARTWORK_MAX_BYTES}-byte read limit"
    # S3 storage can spool the entire object on the first read.
    if storage.size(name) > ARTWORK_MAX_BYTES:
        return limit_message
    with storage.open(name, "rb") as file:
        if isinstance(file, S3File):
            # Enforce the bound on the GET itself even if the object was replaced.
            response = file.obj.get(Range=f"bytes=0-{ARTWORK_MAX_BYTES}")
            with closing(response["Body"]) as body:
                if response["ContentLength"] > ARTWORK_MAX_BYTES:
                    return limit_message
                data = body.read(ARTWORK_MAX_BYTES + 1)
                if len(data) != response["ContentLength"]:
                    raise OSError("Incomplete S3 response")
        else:
            data = file.read(ARTWORK_MAX_BYTES + 1)
    if len(data) > ARTWORK_MAX_BYTES:
        return limit_message
    return _inspect_artwork(BytesIO(data), name, deep=True)


class Command(BaseCommand):
    help = (
        "Check the podcast feeds for missing durations, empty enclosures, empty authors, artwork and covers. "
        "Exits with an error on problems. Writes nothing unless --fill-missing-durations --apply is given."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--deep-artwork",
            action="store_true",
            help="Decode JPEG/PNG artwork pixels after checking dimensions (64 MiB input limit).",
        )
        parser.add_argument(
            "--verify-enclosure-sizes",
            action="store_true",
            help="Compare cached enclosure lengths with current storage metadata once per object (read-only).",
        )
        selection = parser.add_mutually_exclusive_group()
        selection.add_argument("--podcast", metavar="SLUG", help="Select a public, live podcast by unique slug.")
        selection.add_argument(
            "--podcast-id", metavar="ID", type=int, help="Select a public, live podcast by page ID."
        )
        parser.add_argument(
            "--fill-missing-durations",
            action="store_true",
            help="List the audios without a duration that would be probed (dry run unless --apply).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="With --fill-missing-durations: probe the durations with ffprobe and store them.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["apply"] and not options["fill_missing_durations"]:
            raise CommandError("--apply only works together with --fill-missing-durations.")
        if options["verify_enclosure_sizes"] and options["apply"]:
            raise CommandError("--verify-enclosure-sizes is read-only and cannot be combined with --apply.")
        verified: SizeResults | None = {} if options["verify_enclosure_sizes"] else None
        # Restricted podcasts have no public feed (django-cast answers 404).
        public_podcasts = public_posts(Podcast.objects.live()).order_by("path")
        slug, page_id = options["podcast"], options["podcast_id"]
        if slug is not None and page_id is not None:
            raise CommandError("Choose either --podcast or --podcast-id.")
        if slug is not None:
            podcasts = list(public_podcasts.filter(slug=slug))
            if not podcasts:
                raise CommandError(f"No live podcast with slug {slug!r}.")
            if len(podcasts) > 1:
                ids = ", ".join(str(podcast.pk) for podcast in podcasts)
                raise CommandError(f"Ambiguous podcast slug {slug!r}. Select one with --podcast-id. Page IDs: {ids}.")
        elif page_id is not None:
            podcasts = list(public_podcasts.filter(pk=page_id))
            if not podcasts:
                raise CommandError(f"No public live podcast with page ID {page_id}.")
        else:
            podcasts = list(public_podcasts)

        problems: list[Problem] = []
        episode_count = 0
        for podcast in podcasts:
            # A feed lists an episode only with a file in its format.
            episodes = [e for e in self.feed_episodes(podcast) if any(e.podcast_audio.uploaded_audio_files)]
            episode_count += len(episodes)
            if options["fill_missing_durations"]:
                problems += self.fill_missing_durations(episodes, apply=options["apply"])
            problems += self.check_podcast(podcast, deep_artwork=options["deep_artwork"])
            problems += self.check_item_authors(podcast, episodes)
            for episode in episodes:
                problems += self.check_episode(podcast, episode, verified)

        for problem in problems:
            self.stdout.write(str(problem))
        summary = f"Checked {len(podcasts)} podcast(s) and {episode_count} feed episode(s)"
        if problems:
            raise CommandError(f"{summary}: {len(problems)} problem(s).")
        self.stdout.write(self.style.SUCCESS(f"{summary}: no problems."))

    @staticmethod
    def feed_episodes(podcast: Podcast) -> Any:
        """Episodes as the podcast feeds select them (newest first)."""
        return (
            public_posts(Episode.objects.live())
            .descendant_of(podcast)
            .filter(podcast_audio__isnull=False)
            .select_related("podcast_audio", "owner")
            .order_by("-visible_date", "-pk")
        )

    def check_podcast(self, podcast: Podcast, *, deep_artwork: bool) -> list[Problem]:
        where = f"podcast {podcast.slug}"
        problems = []
        if not podcast.author_name.strip():
            problems.append(Problem(where, "author is empty (channel itunes:author)"))
        if podcast.itunes_artwork_id is None:
            problems.append(Problem(where, "iTunes artwork is missing"))
            return problems
        try:
            # Only the file name: an artwork instance without stored dimensions would let
            # Django's ImageField open the file with every Pillow plugin.
            name = (
                ItunesArtWork.objects.filter(pk=podcast.itunes_artwork_id).values_list("original", flat=True).first()
            )
            if not name:
                problems.append(Problem(where, "iTunes artwork is missing"))
                return problems
            storage = ItunesArtWork._meta.get_field("original").storage
            message = _check_stored_artwork(storage, name, deep=deep_artwork)
        except Exception:  # Includes backend-specific storage exceptions.
            message = f"iTunes artwork {podcast.itunes_artwork_id} cannot be read"
        if message:
            problems.append(Problem(where, message))
        return problems

    @staticmethod
    def check_item_authors(podcast: Podcast, episodes: list[Episode]) -> list[Problem]:
        """One problem per podcast for the episodes whose ``<itunes:author>`` renders empty."""
        rebuilt_from_username = cast_settings.CAST_REPOSITORY == "default"
        empty = []
        for episode in episodes:
            owner = episode.owner
            if owner is not None and rebuilt_from_username:
                # What the default feed repository renders (cast.models.repository.contexts).
                owner = get_user_model()(username=owner.username)
            if owner is None or not owner.get_full_name().strip():
                empty.append(episode.slug)
        if not empty:
            return []
        reason = (
            "django-cast's default feed repository keeps only the owner's username"
            if rebuilt_from_username
            else "owner missing or without first and last name"
        )
        examples = ", ".join(empty[:3]) + (", ..." if len(empty) > 3 else "")
        return [
            Problem(
                f"podcast {podcast.slug}",
                f"item itunes:author is empty in {len(empty)} of {len(episodes)} episodes ({reason}): {examples}",
            )
        ]

    def check_episode(self, podcast: Podcast, episode: Episode, verified: SizeResults | None) -> list[Problem]:
        where = f"episode {podcast.slug}/{episode.slug}"
        audio = episode.podcast_audio
        problems = []
        if audio.duration is None:
            problems.append(Problem(where, f"audio {audio.pk} has no duration (empty itunes:duration)"))
        for audio_format, field in audio.uploaded_audio_files:
            try:
                url = field.url
            except Exception:  # S3 raises botocore errors, not OSError
                url = ""
            if not url:
                problems.append(Problem(f"{where} [{audio_format}]", "enclosure has no URL"))
            size_problem = _enclosure_size_problem(audio, audio_format, verified)
            if size_problem:
                problems.append(Problem(f"{where} [{audio_format}]", size_problem))
        if episode.cover_image_id is None and podcast.cover_image_id is None:
            problems.append(Problem(where, "no cover image (neither episode nor podcast)"))
        return problems

    def fill_missing_durations(self, episodes: list[Episode], *, apply: bool) -> list[Problem]:
        episodes_by_audio: dict[int, list[Episode]] = {}
        for episode in episodes:
            if episode.podcast_audio.duration is None:
                episodes_by_audio.setdefault(episode.podcast_audio.pk, []).append(episode)
        problems = []
        for sharing in episodes_by_audio.values():
            audio = sharing[0].podcast_audio
            label = f"audio {audio.pk} ({audio.name})"
            if not apply:
                self.stdout.write(f"{label}: would probe the duration (dry run, use --apply)")
                continue
            files = _audio_files(audio)
            try:
                audio.create_duration()
            except Exception as exc:  # probe errors, but also storage errors from field.url
                problems.append(Problem(label, f"duration probe failed: {exc}"))
                continue
            probed, audio.duration = audio.duration, None
            if probed is None:
                problems.append(Problem(label, "duration probe found no readable file"))
                continue
            with transaction.atomic():
                current = Audio.objects.select_for_update().filter(pk=audio.pk).first()
                stored = current is not None and current.duration is None and _audio_files(current) == files
                if stored:
                    current.duration = probed
                    current.save(update_fields=["duration", "modified"])
                    # The feeds sit behind a response cache that saving an audio does not retire.
                    transaction.on_commit(rotate_feed_cache_generation)
            if current is not None:
                # The final check reads the row as stored now, also after a skipped write.
                for episode in sharing:
                    episode.podcast_audio = current
            if stored:
                self.stdout.write(f"{label}: stored duration {current.duration_str}")
            else:
                self.stdout.write(f"{label}: changed meanwhile, duration left as is")
        return problems

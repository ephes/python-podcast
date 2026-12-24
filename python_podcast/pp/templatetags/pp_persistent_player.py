"""Template helpers for the persistent-audio-player staging proof.

The django-cast ``cast_custom_player`` inclusion tag renders its template with an
isolated context that does not carry context processors, so the persistent flag
is exposed here as a tag that reads the setting directly. ``cast_player_payload``
builds the sanitized payload + ids so a theme's audio block can PUBLISH them
(``json_script`` + an inert play action) instead of rendering an in-body player.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from types import SimpleNamespace
from typing import Any

from cast.models import Blog, Episode
from cast.models.pages import PODLOVE_POSTER_RENDITION_SPEC
from cast.player import build_player_payload
from django import template
from django.conf import settings
from django.db.models import Prefetch, prefetch_related_objects
from django.utils.html import json_script
from django.utils.safestring import mark_safe
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.images import get_image_model
from wagtail.images.models import SourceImageIOError
from wagtail.models import Page

register = template.Library()

CARD_POSTER_RENDITION_SPEC = "max-128x128|format-webp"


def _prefetch_cover_renditions(pages: Iterable[Any]) -> None:
    """Load the poster renditions of the covers of all ``pages`` with one query per database."""
    Image = get_image_model()
    covers = defaultdict(list)
    for page in pages:
        cover = getattr(page, "cover_image", None)
        if isinstance(cover, Image) and not hasattr(cover, "prefetched_renditions"):
            covers[cover._state.db].append(cover)
    for using, images in covers.items():
        renditions = (
            Image.get_rendition_model()
            .objects.using(using)
            .filter(filter_spec__in=(PODLOVE_POSTER_RENDITION_SPEC, CARD_POSTER_RENDITION_SPEC))
        )
        # The attribute Wagtail looks at before it asks its rendition cache.
        prefetch_related_objects(images, Prefetch("renditions", queryset=renditions, to_attr="prefetched_renditions"))


def _payload_post(context: Any, post: Any) -> Any:
    """Return what the payload needs of ``post``, with the covers of all listed cards loaded together."""
    if post is None or not getattr(post, "pk", None):
        return post
    if posts := context.get("posts"):
        has_audio = getattr(context.get("repository"), "has_audio_by_id", {})
        cards = [card for card in posts if has_audio.get(card.pk) is not False]
        _prefetch_cover_renditions([*cards, context.get("blog")])

    episode = post if isinstance(post, Episode) else getattr(post, "specific", post)
    # The payload builder reads post.blog even if the episode has a cover of its
    # own, so pass only the blog whose cover it needs.
    blog = None
    if getattr(episode, "cover_image", None) is None:
        blog = context.get("blog")
        if not isinstance(blog, Blog) or (isinstance(episode, Page) and not episode.is_child_of(blog)):
            blog = getattr(post, "blog", None)
        _prefetch_cover_renditions([blog])
    return SimpleNamespace(
        pk=post.pk,
        specific=episode,
        blog=SimpleNamespace(specific=blog),
        page_url=getattr(post, "page_url", None),
    )


def _card_poster_url(post: Any, request: Any, fallback: str) -> str:
    """Return a small poster for the compact page card.

    The player's payload keeps django-cast's 512 px poster for consumers that
    may render it larger. The initial page card is at most 54 px wide, so it can
    use a much smaller Wagtail rendition and avoid downloading the player-sized
    artwork before anyone starts playback.
    """
    episode = getattr(post, "specific", post)
    cover_image = getattr(episode, "cover_image", None)
    if cover_image is None:
        blog_page = getattr(post, "blog", None)
        blog = getattr(blog_page, "specific", blog_page)
        cover_image = getattr(blog, "cover_image", None)
    if cover_image is None:
        return fallback

    try:
        poster_url = cover_image.get_rendition(CARD_POSTER_RENDITION_SPEC).url
    except (FileNotFoundError, SourceImageIOError):
        # A cached player poster can outlive the original needed for this
        # optional smaller rendition.
        return fallback
    if request is not None and hasattr(request, "build_absolute_uri"):
        poster_url = request.build_absolute_uri(poster_url)
    return poster_url


def _format_duration(seconds: Any) -> str:
    """Render a payload duration (seconds) as a compact human label.

    Used by the episode play card ("Folge abspielen · 45 min"). Returns "" when the
    duration is unknown so the template can omit the label entirely. Only a
    finite positive ``int``/``float`` counts as known: malformed metadata (NaN,
    infinity, booleans, strings, ``None``, zero or negative values) yields ""
    instead of failing the page render.
    """
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return ""
    if not math.isfinite(seconds) or seconds <= 0:
        return ""
    minutes = int(round(seconds / 60))
    if minutes < 1:
        minutes = 1
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest} min" if rest else f"{hours} h"


@register.simple_tag
def pp_persistent_player_enabled() -> bool:
    """Return whether the persistent-audio-player staging proof is enabled."""
    return bool(getattr(settings, "PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER", False))


@register.simple_tag
@mark_safe
def pp_vite_asset_deferred_css(path: str, app: str) -> str:
    """Render a Vite module while making its dependent CSS non-blocking.

    The custom player does not exist before the first play action, so its Vite
    stylesheet can download at print-media priority without delaying FCP/LCP.
    The module script and modulepreload tags keep django-vite's normal output.
    """
    asset_html = DjangoViteAssetLoader.instance().generate_vite_asset(path, app)
    return asset_html.replace(
        'rel="stylesheet"',
        'rel="stylesheet" media="print" onload="this.media=\'all\'"',
    )


def _payload_identity(audio: Any, post: Any) -> str:
    """Return the id suffix shared by a payload script and its play card."""
    post_pk = getattr(post, "pk", None)
    if post_pk is None:
        return f"{audio.pk}"
    return f"{audio.pk}-post-{post_pk}"


@register.simple_tag(takes_context=True)
def cast_player_payload(context: dict[str, Any], audio: Any, post: Any) -> dict[str, Any]:
    """Return the sanitized custom-player payload + ids for ``audio``.

    Use as ``{% cast_player_payload value page as payload %}``; the theme then
    renders ``{{ payload.player_script }}`` (a ``json_script``) plus an inert
    ``[data-cast-play="{{ payload.payload_id }}"]`` action. The same payload
    contract as django-cast's ``cast_custom_player`` drives the single live
    persistent player, with no in-body ``<cast-audio-player>``.

    The payload carries post context (cover poster, transcript link), so its ids name the
    audio *and* the post: ``cast-player-data-<audio pk>-post-<post pk>``. Two
    posts that reuse one audio on an overview therefore publish two distinct
    payloads, while the same post keeps one id on its detail page and on every
    list card, which is what lets a card mirror the playing dock after
    navigation. Without a saved post the audio-only django-cast id
    ``cast-player-data-<audio pk>`` is kept.
    Repeated blocks in one render reuse the card data with an empty script.
    """
    request = context.get("request")
    post = _payload_post(context, post)
    identity = _payload_identity(audio, post)
    rendered = context.get("_pp_player_payloads")
    if rendered is not None and identity in rendered:
        return rendered[identity]

    payload = build_player_payload(audio, post=post, request=request)
    payload_id = f"cast-player-data-{identity}"
    poster = payload.get("poster", "")
    card = {
        "player_script": json_script(payload, payload_id),
        "payload_id": payload_id,
        "player_id": f"cast-player-{identity}",
        "title": payload.get("title", ""),
        # The dock can use the player-sized payload poster after interaction;
        # the initial card gets a responsive rendition sized for its 46–54 px
        # display box. Empty poster / "" duration are omitted in the template.
        "poster": poster,
        "card_poster": _card_poster_url(post, request, poster) if poster else "",
        "duration_display": _format_duration(payload.get("duration")),
    }
    if rendered is not None:
        rendered[identity] = {**card, "player_script": ""}
    return card

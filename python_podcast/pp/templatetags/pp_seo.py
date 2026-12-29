"""Canonical URLs, feed autodiscovery links (docs/seo.rst) and the pp site language."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from typing import Any

from cast.models import Blog
from cast.models.pages import SOCIAL_COVER_RENDITION_SPEC
from cast.renditions import get_rendition_or_none
from cast.site_lookup import get_site_specific_unrestricted_page_or_404
from django import template
from django.conf import settings
from django.http import Http404
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from wagtail.models import Site

register = template.Library()

# Parameters that never change the list: campaign and click tracking.
TRACKING_PARAMETERS = frozenset({"fbclid", "gclid", "mc_cid", "mc_eid", "msclkid"})


def _only_paginated(request: Any) -> bool:
    """True when the query holds nothing but ``page`` and tracking parameters.

    Any other parameter, even an empty one, may filter, search or order the
    list, so the page is not treated as a plain follow-up page.
    """
    return all(key == "page" or key.startswith("utm_") or key in TRACKING_PARAMETERS for key in request.GET.keys())


@register.simple_tag(takes_context=True)
def pp_list_canonical_url(context: Any) -> str:
    """The list URL, with ``?page=N`` for plain follow-up pages.

    Lists with other parameters (filters, searches, orderings) point to the
    unfiltered list; robots.txt closes the facet filters to crawlers.
    """
    url = context["canonical_url"]
    page_number = context.get("page_number") or 1
    request = context.get("request")
    if page_number > 1 and request is not None and _only_paginated(request):
        return f"{url}?page={page_number}"
    return url


def _site_root_url(request: Any) -> str:
    site = Site.find_for_request(request)
    if site is None:
        return request.build_absolute_uri("/").rstrip("/")
    return site.root_url


@register.simple_tag(takes_context=True)
def pp_site_url(context: Any, path: str) -> str:
    """Absolute URL of ``path`` on the Wagtail site's host, like page canonicals.

    Alias domains that serve the site without a redirect resolve to the default
    site, so their canonical links name the main host.
    """
    return f"{_site_root_url(context['request'])}{path}"


# Podcast feeds listed for autodiscovery, in this order. Podcast apps take the
# first alternate link, so it is the MP3 feed every app can play.
AUTODISCOVERY_AUDIO_FORMATS = ("mp3", "m4a")


def _is_podcast(blog: Any) -> bool:
    """True for a podcast, also when ``blog`` is the plain Blog row of one.

    Post and episode pages get their blog through the parent page's ``blog``
    accessor, a ``Blog`` instance even for a podcast. Its content type still
    names the podcast class (no query: content types are cached).
    """
    if getattr(blog, "is_podcast", False):
        return True
    return bool(getattr(getattr(blog, "specific_class", None), "is_podcast", False))


def _feeds_are_public(request: Any, blog: Any) -> bool:
    """The feed routes' own lookup finds this blog: the unique live blog with
    its slug on the request's site, without direct or inherited view
    restrictions."""
    try:
        found = get_site_specific_unrestricted_page_or_404(Blog, request, slug=blog.slug)
    except Http404:
        return False
    return found.pk == blog.pk


@register.simple_tag(takes_context=True)
def pp_feed_alternates(context: Any) -> list[dict[str, Any]]:
    """Feed autodiscovery links for the pages of a blog or podcast.

    Podcasts list their podcast feeds first (MP3, then M4A, ``podcast`` set),
    so apps that are given the site address find a feed with enclosures. Then
    the blog's RSS and Atom feeds follow, which carry no audio. Pages without
    a blog in the context (flat pages, error pages) get no links, and neither
    do blogs whose feed routes would answer 404: shows with view restrictions
    and slugs that are not unique on the site.
    """
    blog = context.get("blog")
    request = context.get("request")
    slug = getattr(blog, "slug", None)
    if not slug or request is None:
        return []
    feeds: list[tuple[str, dict[str, str], str, str, bool]] = []
    if _is_podcast(blog):
        for audio_format in AUTODISCOVERY_AUDIO_FORMATS:
            feeds.append(
                (
                    "cast:podcast_feed_rss",
                    {"slug": slug, "audio_format": audio_format},
                    "application/rss+xml",
                    f"Podcast, {audio_format.upper()}",
                    True,
                )
            )
    feeds.append(("cast:latest_entries_feed", {"slug": slug}, "application/rss+xml", "Blog, RSS", False))
    feeds.append(("cast:latest_entries_atom_feed", {"slug": slug}, "application/atom+xml", "Blog, Atom", False))
    if not _feeds_are_public(request, blog):
        return []
    paths = [reverse(url_name, kwargs=kwargs) for url_name, kwargs, *_rest in feeds]
    root_url = _site_root_url(request)
    return [
        {"type": feed_type, "title": f"{blog.title} ({label})", "href": f"{root_url}{path}", "podcast": podcast}
        for path, (_url_name, _kwargs, feed_type, label, podcast) in zip(paths, feeds, strict=True)
    ]


# Characters that could end the JSON-LD <script> element or open markup.
JSON_LD_ESCAPES = {ord("<"): "\\u003C", ord(">"): "\\u003E", ord("&"): "\\u0026"}


# Elements whose bounds separate words: line breaks and block elements.
BLOCK_TAGS = frozenset({"br", "p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(rich_text: Any) -> str:
    """Rich text as one line of plain text; the template escapes it again.

    The HTML parser keeps attribute values out of the text, and block
    boundaries become spaces, so adjacent paragraphs stay separate words.
    """
    extractor = _TextExtractor()
    extractor.feed(str(rich_text or ""))
    extractor.close()
    return " ".join("".join(extractor.parts).split())


def _social_image(blog: Any, request: Any) -> dict[str, Any] | None:
    """The blog cover as the JPEG rendition django-cast uses for episode cards.

    The source may be WebP, which not every link preview shows. Wagtail creates
    the rendition on the first request and stores it. The list works without
    the preview, so a broken cover or an error of the media storage counts as
    no cover.
    """
    cover_image = blog.cover_image
    if cover_image is None:
        return None
    rendition = get_rendition_or_none(cover_image, SOCIAL_COVER_RENDITION_SPEC)
    if rendition is None:
        return None
    return {
        "url": request.build_absolute_uri(rendition.url),
        "width": rendition.width,
        "height": rendition.height,
        "alt": blog.cover_alt_text,
    }


@register.simple_tag(takes_context=True)
def pp_website_card(context: Any) -> dict[str, Any]:
    """Link preview of a show's episode list: an og/twitter website card.

    Title and description follow the list's search metadata (SEO title, search
    description, then the show description), the URL is the list's canonical
    URL. A podcast's list also gets ``PodcastSeries`` JSON-LD where the card
    names the show's own address (page 1, and filtered lists, which point
    there), with the MP3 podcast feed as ``webFeed``.
    """
    blog = context.get("blog")
    request = context.get("request")
    if blog is None or request is None:
        return {}
    description = blog.search_description or _plain_text(blog.description) or blog.title
    card: dict[str, Any] = {
        "title": blog.seo_title or blog.title,
        "description": description,
        "url": pp_list_canonical_url(context),
        "site_name": blog.title,
        "image": _social_image(blog, request),
    }
    if _is_podcast(blog) and card["url"] == context.get("canonical_url"):
        series: dict[str, Any] = {
            "@context": "https://schema.org",
            "@type": "PodcastSeries",
            "name": blog.title,
            "description": description,
            "url": card["url"],
        }
        web_feed = next((feed["href"] for feed in pp_feed_alternates(context) if feed["podcast"]), None)
        if web_feed:
            series["webFeed"] = web_feed
        if card["image"]:
            series["image"] = card["image"]["url"]
        if blog.author_name:
            series["author"] = {"@type": "Person", "name": blog.author_name}
        payload = json.dumps(series, ensure_ascii=False).translate(JSON_LD_ESCAPES)
        card["json_ld"] = mark_safe(f'<script type="application/ld+json">{payload}</script>')
    return card


@register.simple_tag
def pp_page_meta(description: str) -> dict[str, str]:
    """Search metadata for a flat page, shaped like a page for the theme bases.

    bootstrap5 reads ``page.search_description`` (with ``page.title`` as a
    filter argument, which must exist); pp and react render their
    ``description`` block, which the flat page fills from the same value.
    """
    return {"search_description": description, "seo_title": "", "title": ""}


@register.simple_tag
def pp_site_language() -> str:
    """The site's language for ``<html lang>``.

    ``LANGUAGE_CODE`` from the settings, not the active language: django-cast
    activates the newsletter language while it renders a newsletter page, and
    the pp chrome around it stays German. Also works without a request (500).
    """
    return settings.LANGUAGE_CODE


# Format names of the Podlove Subscribe Button where they differ from django-cast's.
SUBSCRIBE_BUTTON_FORMATS = {"m4a": "aac", "oga": "ogg"}


@register.simple_tag(takes_context=True)
def pp_subscribe_button_data(context: Any, podcast_feeds: Any) -> dict[str, Any]:
    """The podcast as the Podlove Subscribe Button reads it (``window.podcastData``)."""
    blog = context["blog"]
    request = context["request"]
    data: dict[str, Any] = {
        "title": blog.title,
        "subtitle": blog.subtitle,
        "description": strip_tags(blog.description),
        "feeds": [],
    }
    if blog.itunes_artwork:
        data["cover"] = blog.itunes_artwork.original.url
    for feed in podcast_feeds:
        entry = {
            "type": "audio",
            "format": SUBSCRIBE_BUTTON_FORMATS.get(feed["format"], feed["format"]),
            "url": f"{request.scheme}://{request.get_host()}{feed['rss_url']}",
        }
        if context.get("apple_podcasts_url"):
            entry["directory-url-itunes"] = context["apple_podcasts_url"]
        data["feeds"].append(entry)
    return data

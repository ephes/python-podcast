"""Canonical URLs, feed autodiscovery links (docs/seo.rst) and the pp site language."""

from __future__ import annotations

from typing import Any

from django import template
from django.conf import settings
from django.urls import NoReverseMatch, reverse
from wagtail.models import Page, Site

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


def _has_view_restrictions(blog: Any) -> bool:
    """Direct or inherited view restrictions: the feed routes answer 404 then.

    Cached repository projections carry no tree path, so those are looked up.
    """
    page = blog if getattr(blog, "path", "") else Page.objects.filter(pk=blog.pk).first()
    return page is None or page.get_view_restrictions().exists()


@register.simple_tag(takes_context=True)
def pp_feed_alternates(context: Any) -> list[dict[str, Any]]:
    """Feed autodiscovery links for the pages of a blog or podcast.

    Podcasts list their podcast feeds first (MP3, then M4A, ``podcast`` set),
    so apps that are given the site address find a feed with enclosures. Then
    the blog's RSS and Atom feeds follow, which carry no audio. Pages without
    a blog in the context (flat pages, error pages) get no links, and neither
    do blogs whose feeds are not public: shows with view restrictions, and
    slugs the feed routes cannot address (non-ASCII Wagtail slugs).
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
    try:
        paths = [reverse(url_name, kwargs=kwargs) for url_name, kwargs, *_rest in feeds]
    except NoReverseMatch:
        return []
    if _has_view_restrictions(blog):
        return []
    root_url = _site_root_url(request)
    return [
        {"type": feed_type, "title": f"{blog.title} ({label})", "href": f"{root_url}{path}", "podcast": podcast}
        for path, (_url_name, _kwargs, feed_type, label, podcast) in zip(paths, feeds, strict=True)
    ]


@register.simple_tag
def pp_site_language() -> str:
    """The site's language for ``<html lang>``.

    ``LANGUAGE_CODE`` from the settings, not the active language: django-cast
    activates the newsletter language while it renders a newsletter page, and
    the pp chrome around it stays German. Also works without a request (500).
    """
    return settings.LANGUAGE_CODE

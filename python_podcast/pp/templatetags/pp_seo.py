"""Canonical URLs for the pp and bootstrap5 themes (docs/seo.rst) and the pp site language."""

from __future__ import annotations

from typing import Any

from django import template
from django.conf import settings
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


@register.simple_tag(takes_context=True)
def pp_site_url(context: Any, path: str) -> str:
    """Absolute URL of ``path`` on the Wagtail site's host, like page canonicals.

    Alias domains that serve the site without a redirect resolve to the default
    site, so their canonical links name the main host.
    """
    request = context["request"]
    site = Site.find_for_request(request)
    if site is None:
        return request.build_absolute_uri(path)
    return f"{site.root_url}{path}"


@register.simple_tag
def pp_site_language() -> str:
    """The site's language for ``<html lang>``.

    ``LANGUAGE_CODE`` from the settings, not the active language: django-cast
    activates the newsletter language while it renders a newsletter page, and
    the pp chrome around it stays German. Also works without a request (500).
    """
    return settings.LANGUAGE_CODE

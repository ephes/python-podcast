"""Canonical URL of the episode list in the pp theme (docs/seo.rst)."""

from __future__ import annotations

from typing import Any

from django import template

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

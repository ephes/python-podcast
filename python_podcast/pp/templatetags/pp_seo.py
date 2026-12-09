"""Canonical URL of the episode list in the pp theme (docs/seo.rst)."""

from __future__ import annotations

from typing import Any

from django import template

register = template.Library()


def _filters_active(request: Any, filterset: Any) -> bool:
    """True when a query parameter of the list's filterset has a value.

    Range filters use suffixed parameters (``date_after``, ``date_before``), so a
    parameter counts when it is a filter name or starts with ``<name>_``.
    """
    names = list(getattr(filterset, "filters", None) or ())
    for key, values in request.GET.lists():
        if not any(value for value in values):
            continue
        if any(key == name or key.startswith(f"{name}_") for name in names):
            return True
    return False


@register.simple_tag(takes_context=True)
def pp_list_canonical_url(context: Any) -> str:
    """The list URL, with ``?page=N`` for unfiltered follow-up pages.

    Filtered lists, including searches and orderings, point to the unfiltered
    list; robots.txt closes the facet filters to crawlers.
    """
    url = context["canonical_url"]
    page_number = context.get("page_number") or 1
    request = context.get("request")
    if page_number > 1 and request is not None and not _filters_active(request, context.get("filterset")):
        return f"{url}?page={page_number}"
    return url

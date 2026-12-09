"""Canonical URL of the episode list in the pp theme (docs/seo.rst)."""

from __future__ import annotations

from typing import Any

from django import template

register = template.Library()


def _filters_active(request: Any, filterset: Any) -> bool:
    """True when a filter of the list receives a non-empty value.

    The values are read through the filter form's widgets, like the filterset
    itself does: range filters read ``date_after`` and ``date_before``, a
    repeated parameter counts with its last value, and parameters the form
    does not read (tracking tags) are ignored.
    """
    form = getattr(filterset, "form", None)
    if form is None:
        return False
    for name, field in form.fields.items():
        value = field.widget.value_from_datadict(request.GET, {}, form.add_prefix(name))
        values = value if isinstance(value, (list, tuple)) else [value]
        if any(item not in (None, "") for item in values):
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

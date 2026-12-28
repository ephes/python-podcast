from __future__ import annotations

from cast.follow_links import get_follow_links
from cast.models import TemplateBaseDirectory
from cast.models.theme import get_template_base_dir
from django.conf import settings

# Themes whose base template has a text-only ``title`` block and a ``content``
# block, which the flat pages and 429.html fill (react through its page.html).
# ``plain`` wraps the <title> tag in its block and has no ``content``.
FLAT_PAGE_THEMES = frozenset({"pp", "bootstrap5", "bootstrap4", "vue", "react", "svelte", "webcomponents"})
FLAT_PAGE_FALLBACK_THEME = "bootstrap5"


def default_follow_links(request) -> dict[str, dict[str, str]]:
    return {"default_follow_links": get_follow_links(None)}


def persistent_audio_player(request) -> dict:
    """Expose the persistent-audio-player staging flag + a session-aware base.

    ``persistent_audio_player`` drives the `pp` theme persistent-player region,
    the per-episode payload publisher, and the enhanced-navigation wiring.
    Defaults to False so production keeps the shipped page-local custom player.

    ``cast_session_base_template`` is the active (session/query-aware) theme base,
    so flat ``TemplateView`` pages (about/dsgvo/impressum) and ``429.html``
    follow the selected theme. django-cast's ``cast_base_template`` resolves
    to the *site default* only, which would otherwise keep these pages on
    bootstrap5 (no ``#paging-area``) and break enhanced navigation to them
    under the `pp` proof. A theme whose base those pages cannot fill (not in
    ``FLAT_PAGE_THEMES``) is replaced by the site default theme, or bootstrap5.
    """
    site_default = template_base_dir = FLAT_PAGE_FALLBACK_THEME
    try:
        site_default = TemplateBaseDirectory.for_request(request).name
        template_base_dir = get_template_base_dir(request, site_default)
    except Exception:  # noqa: BLE001 - never break rendering on theme lookup
        pass
    if template_base_dir not in FLAT_PAGE_THEMES:
        template_base_dir = site_default if site_default in FLAT_PAGE_THEMES else FLAT_PAGE_FALLBACK_THEME
    return {
        "persistent_audio_player": bool(getattr(settings, "PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER", False)),
        "cast_session_base_template": f"cast/{template_base_dir}/base.html",
        # Wagtail copies the template variables when rendering each StreamField
        # block. The blocks share this mapping for this render only.
        "_pp_player_payloads": {},
    }

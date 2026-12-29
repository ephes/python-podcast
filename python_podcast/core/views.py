from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from cast.views.theme import select_theme as cast_select_theme
from django.conf import settings
from django.http import FileResponse, HttpRequest, HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_http_methods
from wagtail.models import Site


def sitemap_url(request: HttpRequest) -> str:
    """Absolute sitemap URL on the Wagtail site's host, like the sitemap entries."""
    site = Site.find_for_request(request)
    if site is None:
        return request.build_absolute_uri(reverse("sitemap"))
    return f"{site.root_url}{reverse('sitemap')}"


def without_theme_preview(url: str) -> str:
    """The address without ``?theme=``, which would win over the theme that a visitor just chose."""
    parts = urlsplit(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(name, value) for name, value in query if name not in ("theme", "template_base_dir")]
    return url if kept == query else parts._replace(query=urlencode(kept)).geturl()


def select_theme(request: HttpRequest) -> HttpResponse:
    """django-cast's view for the choice of a theme, with a way back that shows this theme."""
    response = cast_select_theme(request)
    if "Location" in response:
        response["Location"] = without_theme_preview(response["Location"])
    return response


@require_http_methods(["GET", "HEAD"])
@cache_control(max_age=60 * 60 * 24, public=True)  # one day
def robots_txt(request: HttpRequest) -> HttpResponse:
    content = "\n".join(
        [
            "User-agent: *",
            "Disallow: /admin/",
            "Disallow: /cms/",
            # Every combination of the django-cast blog index filters is its
            # own URL, and crawlers walk them all. Match each filter parameter
            # at a query parameter boundary (first or later parameter), so
            # look-alikes such as utm_tag_facets stay crawlable.
            "Disallow: /*?date_facets=",
            "Disallow: /*?*&date_facets=",
            "Disallow: /*?tag_facets=",
            "Disallow: /*?*&tag_facets=",
            "Disallow: /*?category_facets=",
            "Disallow: /*?*&category_facets=",
            "",
            f"Sitemap: {sitemap_url(request)}",
        ]
    )
    return HttpResponse(f"{content}\n", content_type="text/plain; charset=utf-8")


@require_http_methods(["GET", "HEAD"])
@cache_control(max_age=60 * 60 * 24, public=True)  # one day
def favicon(request: HttpRequest) -> FileResponse:
    """The icon browsers ask for by themselves where a page's theme names none."""
    file = Path(str(settings.APPS_DIR)) / "static" / "images" / "favicons" / "favicon.ico"
    return FileResponse(file.open("rb"), content_type="image/x-icon")

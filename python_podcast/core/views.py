from pathlib import Path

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

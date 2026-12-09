"""XML sitemap of the indexable Wagtail pages (``/sitemap.xml``).

Wagtail's sitemap lists every live, public page of the request's site. The
python-podcast sitemap leaves out two kinds of pages that search engines should
not index:

* pages below a blog or podcast with ``noindex`` set (the blog itself and all
  its posts and episodes render ``<meta name="robots" content="noindex">``);
* pages whose URL a Django route serves instead of Wagtail, such as the site
  root ``/``, which redirects to ``/show/``.

Locations use the Wagtail ``Site`` hostname, like the canonical links of the
pages. See docs/seo.rst.
"""

from urllib.parse import unquote, urlsplit

from django.db.models import Q
from django.urls import Resolver404, resolve
from wagtail import views as wagtail_views
from wagtail.contrib.sitemaps import Sitemap


class IndexablePagesSitemap(Sitemap):
    def items(self):
        from cast.models import Blog

        pages = super().items()
        noindex_paths = list(Blog.objects.filter(noindex=True).values_list("path", flat=True))
        if noindex_paths:
            below_noindex_blog = Q()
            for path in noindex_paths:
                below_noindex_blog |= Q(path__startswith=path)
            pages = pages.exclude(below_noindex_blog)
        return pages

    def _urls(self, page, protocol, domain):
        return [url for url in super()._urls(page, protocol, domain) if _served_by_wagtail(url["location"])]


def _served_by_wagtail(location: str) -> bool:
    try:
        # Locations are percent-encoded (Unicode slugs); Django resolves the
        # decoded request path.
        match = resolve(unquote(urlsplit(location).path))
    except Resolver404:
        return False
    return match.func is wagtail_views.serve

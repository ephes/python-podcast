"""The htmx theme (cast-htmx) is installed, offered and has the links of this site."""

import pytest
from cast.models.theme import get_template_base_dir_choices
from django.conf import settings


def test_htmx_theme_is_offered():
    assert "cast_htmx.apps.CastHtmxConfig" in settings.INSTALLED_APPS
    assert ("htmx", "htmx") in get_template_base_dir_choices()


@pytest.mark.django_db
def test_blog_and_post_render_with_the_htmx_theme(client):
    from cast import devdata
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale, Page, Site

    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    blog = devdata.create_blog(owner=devdata.create_user(name="htmx-theme"), site=site)
    blog.template_base_dir = "htmx"
    blog.save()
    post = devdata.create_post(blog=blog)

    for url, sheet in ((blog.url, "list"), (post.url, "post")):
        response = client.get(url)
        assert response.status_code == 200
        html = response.content.decode()
        assert f'<div class="sheet sheet--{sheet}"' in html
        assert '<link rel="me" href="https://fedi.wersdoerfer.de/@jochen">' in html
        assert html.count('rel="canonical"') == 1
        assert html.count('type="application/rss+xml"') == 1

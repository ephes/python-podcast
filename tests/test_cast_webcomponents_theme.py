"""The Web Components theme (cast-webcomponents) is installed, offered and has the links of this site."""

import pytest
from cast.models.theme import get_template_base_dir_choices
from django.conf import settings
from django.utils import translation


def test_webcomponents_theme_is_offered():
    assert "cast_webcomponents.apps.CastWebcomponentsConfig" in settings.INSTALLED_APPS
    assert ("webcomponents", "Web Components") in get_template_base_dir_choices()


def test_webcomponents_theme_keeps_the_texts_of_the_other_themes():
    with translation.override("de"):
        assert translation.gettext("Hosts and Guests") == "Hosts und Gäste"
        assert translation.gettext("Comments are closed.") == "Die Kommentare sind geschlossen."


@pytest.mark.django_db
def test_blog_and_post_render_with_the_webcomponents_theme(client):
    from cast import devdata
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale, Page, Site

    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    blog = devdata.create_blog(owner=devdata.create_user(name="webcomponents-theme"), site=site)
    blog.template_base_dir = "webcomponents"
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
        # Not "/": its redirect loads the page anew and ends the playing episode.
        assert '<a href="/show/"' in html

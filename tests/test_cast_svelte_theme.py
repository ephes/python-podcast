"""The Svelte theme (cast-svelte) is installed and offered in django-cast's theme chooser."""

from pathlib import Path

import cast_svelte
import pytest
from cast.models.theme import get_template_base_dir_choices
from django.conf import settings
from django.template.loader import get_template
from django.urls import reverse


def test_svelte_theme_is_offered():
    assert "cast_svelte.apps.CastSvelteConfig" in settings.INSTALLED_APPS
    assert ("svelte", "Svelte") in get_template_base_dir_choices()


def test_svelte_theme_templates_and_bundle_are_available():
    get_template("cast/svelte/base.html")
    get_template("cast/svelte/post_body.html")
    manifest = Path(cast_svelte.__file__).parent / "static" / "cast_svelte" / "manifest.json"
    assert manifest.is_file()


@pytest.fixture
def svelte_blog(db):
    from cast import devdata
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale, Page, Site

    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    blog = devdata.create_blog(owner=devdata.create_user(name="svelte-theme"), site=site)
    blog.template_base_dir = "svelte"
    blog.save()
    return blog


def test_blog_and_post_render_with_the_svelte_theme(client, svelte_blog):
    from cast import devdata

    post = devdata.create_post(blog=svelte_blog)
    index = client.get(svelte_blog.url)
    assert index.status_code == 200
    assert '<article class="sv-entry' in index.content.decode()
    assert "cast_svelte/main-" in index.content.decode()
    detail = client.get(post.url)
    assert detail.status_code == 200
    assert '<article class="sv-post' in detail.content.decode()


@pytest.mark.parametrize("path", ["/about/", "/impressum/", "/datenschutzerklaerung/", None])
def test_pages_without_a_blog_render_with_svelte_selected(client, svelte_blog, path):
    chooser = reverse("cast:select-theme")
    path = path or chooser
    assert client.post(chooser, {"template_base_dir": "svelte", "next": "/"}).status_code == 302
    response = client.get(path)
    assert response.status_code == 200
    content = response.content.decode()
    assert 'data-sv-page="svelte"' in content

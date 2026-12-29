"""Choosing a theme while the address shows the preview of another one (``core.views.select_theme``)."""

import pytest
from bs4 import BeautifulSoup
from django.conf import settings
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader

CHOOSER = reverse("cast:select-theme")


@pytest.fixture
def blog(db, monkeypatch):
    from cast import devdata
    from wagtail.coreutils import get_supported_content_language_variant
    from wagtail.models import Locale, Page, Site

    # The test settings know no bundles of the themes.
    for name in ("generate_vite_asset", "generate_vite_asset_url", "generate_vite_ws_client"):
        monkeypatch.setattr(DjangoViteAssetLoader, name, lambda *args, **kwargs: "")

    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    root = Page.get_first_root_node() or Page.add_root(instance=Page(title="Root", slug="root"))
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", root_page=root, is_default_site=True)
    return devdata.create_blog(owner=devdata.create_user(name="select-theme"), site=site)


@pytest.mark.parametrize("parameter", ["theme", "template_base_dir"])
def test_the_chosen_theme_replaces_the_preview(client, blog, parameter):
    page = client.get(blog.url, {parameter: "bootstrap5", "page": "1"})
    assert "cast/bootstrap5/base.html" in [template.name for template in page.templates]
    form = BeautifulSoup(page.content, "html.parser").select_one(f'form[action="{CHOOSER}"]')

    chosen = client.post(
        CHOOSER,
        {"template_base_dir": "webcomponents", "next": form.select_one('[name="next"]')["value"]},
        follow=True,
    )

    assert chosen.redirect_chain == [(f"{blog.url}?page=1", 302)]
    assert "cast/webcomponents/base.html" in [template.name for template in chosen.templates]


@pytest.mark.parametrize(
    "address, expected",
    [
        ("/show/?theme=pp", "/show/"),
        (
            "/show/?tag=a&theme=pp&tag=b%20c&search=&template_base_dir=vue&page=2#list",
            "/show/?tag=a&tag=b+c&search=&page=2#list",
        ),
        # Nothing to take away: the address stays as it is.
        ("/show/?tag=b%20c&subtheme=pp", "/show/?tag=b%20c&subtheme=pp"),
        ("https://foreign.example/?theme=pp", CHOOSER),
    ],
)
def test_only_the_preview_leaves_the_address(client, blog, address, expected):
    response = client.post(CHOOSER, {"template_base_dir": "vue", "next": address})

    assert response.status_code == 302
    assert response["Location"] == expected
    assert client.session["template_base_dir"] == "vue"

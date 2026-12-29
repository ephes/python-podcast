"""Imprint and privacy are one click away on every page of the themes from other packages, and in ``plain``."""

import pytest
from django.urls import reverse
from django_vite.core.asset_loader import DjangoViteAssetLoader

from tests.test_cast_svelte_theme import svelte_blog as blog  # noqa: F401

THEMES = ["vue", "react", "svelte", "webcomponents", "plain"]


@pytest.mark.parametrize("theme", THEMES)
def test_every_page_links_about_imprint_and_privacy(client, blog, theme, monkeypatch):  # noqa: F811
    from cast import devdata

    # The test settings know no bundle of the Vue theme.
    for name in ("generate_vite_asset", "generate_vite_asset_url", "generate_vite_ws_client"):
        monkeypatch.setattr(DjangoViteAssetLoader, name, lambda *args, **kwargs: "")

    blog.template_base_dir = theme
    blog.save()
    post = devdata.create_post(blog=blog)
    # Pages that belong to no blog follow the visitor's choice.
    client.post(reverse("cast:select-theme"), {"template_base_dir": theme, "next": "/"})
    paths = [blog.url, f"{blog.url}?search=nothing", post.url]
    if theme != "plain":  # The pages below have no version in plain, see FLAT_PAGE_THEMES.
        paths += ["/about/", "/impressum/", "/datenschutzerklaerung/"]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200
        footer = response.content.decode().rpartition("<footer")[2]
        for name in ("about", "impressum", "dsgvo"):
            if theme == "webcomponents" and name == "about":
                continue  # In its header.
            assert f'href="{reverse(name)}"' in footer, (path, name)


@pytest.mark.parametrize("theme", ["vue", "react", "svelte", "webcomponents"])
def test_the_links_keep_a_preview(client, blog, theme, monkeypatch):  # noqa: F811
    for name in ("generate_vite_asset", "generate_vite_asset_url", "generate_vite_ws_client"):
        monkeypatch.setattr(DjangoViteAssetLoader, name, lambda *args, **kwargs: "")

    footer = client.get(blog.url, {"theme": theme}).content.decode().rpartition("<footer")[2]
    for name in ("impressum", "dsgvo"):
        assert f'href="{reverse(name)}?theme={theme}"' in footer

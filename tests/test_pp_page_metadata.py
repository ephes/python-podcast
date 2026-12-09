import pytest
from bs4 import BeautifulSoup
from cast.models import Episode, Podcast
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, Locale, Page, Site

from python_podcast.users.tests.factories import UserFactory


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("show_seo_title", "episode_seo_title", "noindex", "robots"),
    [
        ("", "", False, "index, follow"),
        ("Das Archiv", 'Hören & Lesen <Teil "2">', True, "noindex, nofollow"),
    ],
)
def test_pp_page_metadata(client, settings, monkeypatch, show_seo_title, episode_seo_title, noindex, robots):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)
    owner = UserFactory()
    show = root.add_child(
        instance=Podcast(
            title="Folgen & Gäste",
            slug="show",
            template_base_dir="pp",
            seo_title=show_seo_title,
            noindex=noindex,
            owner=owner,
        )
    )
    episode = show.add_child(
        instance=Episode(title="Testfolge", slug="testfolge", seo_title=episode_seo_title, owner=owner)
    )

    for path, expected_title in [
        ("/show/testfolge/", f"{episode_seo_title or episode.title} (python-podcast)"),
        ("/show/", show_seo_title or show.title),
    ]:
        response = client.get(path, {"utm_source": "test"})
        assert response.status_code == 200
        head = BeautifulSoup(response.content, "html.parser").head
        assert [tag.get_text() for tag in head.select("title")] == [expected_title]
        assert [tag["href"] for tag in head.select('link[rel~="canonical"]')] == [f"http://testserver{path}"]
        assert [tag["content"] for tag in head.select('meta[name="robots"]')] == [robots]

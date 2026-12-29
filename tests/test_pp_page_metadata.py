import json
from datetime import timedelta
from urllib.parse import urlsplit

import pytest
from allauth.core.ratelimit import respond_429
from bs4 import BeautifulSoup
from cast.models import (
    Audio,
    Blog,
    Episode,
    Podcast,
    Post,
    TemplateBaseDirectory,
)
from cast.models.pages import PODLOVE_POSTER_RENDITION_SPEC
from django.template.loader import render_to_string
from django.test import RequestFactory
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.images.models import Image
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Collection, Locale, Page, PageViewRestriction, Site

from python_podcast.users.tests.factories import UserFactory

THEMES = ["pp", "bootstrap5"]
# The plain base has no text-only title and no content block: the flat pages
# and the 429 page fall back to the site default (bootstrap5 here).
NAVIGATION_ASSETS = {"pp": "pp-v3", "bootstrap5": "bootstrap5-v2", "plain": "bootstrap5-v2"}
# Leftovers of the theme skeleton that must not reach any page.
PLACEHOLDERS = ["Title of my Site", "Description of my site", "The header", "The footer", "Implement in your own"]


@pytest.fixture
def site_root(settings, monkeypatch):
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_asset", lambda *args, **kwargs: "")
    monkeypatch.setattr(DjangoViteAssetLoader, "generate_vite_ws_client", lambda *args, **kwargs: "")
    Locale.objects.get_or_create(language_code=get_supported_content_language_variant(settings.LANGUAGE_CODE))
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    root = Page.get_first_root_node() or Page.add_root(title="Root")
    Site.objects.all().delete()
    site = Site.objects.create(hostname="testserver", port=80, root_page=root, is_default_site=True)
    # The live site default theme.
    TemplateBaseDirectory.objects.create(site=site, name="bootstrap5")
    return site


def add_show(site, theme="pp", **kwargs):
    owner = UserFactory()
    show = site.root_page.add_child(
        instance=Podcast(title="Folgen & Gäste", slug="show", template_base_dir=theme, owner=owner, **kwargs)
    )
    return show, owner


def parse(response_or_html):
    content = getattr(response_or_html, "content", response_or_html)
    if isinstance(content, bytes):
        content = content.decode()
    return BeautifulSoup(content, "html.parser"), content


def assert_page_chrome(soup, content, expected_title):
    """Exactly one nonempty title with the expected text, site language, no skeleton text."""
    titles = [tag.get_text().strip() for tag in soup.select("title")]
    assert titles == [expected_title]
    assert soup.html["lang"].lower().startswith("de")
    for placeholder in PLACEHOLDERS:
        assert placeholder not in content


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("show_seo_title", "episode_seo_title", "noindex", "robots"),
    [
        ("", "", False, "index, follow"),
        ("Das Archiv", 'Hören & Lesen <Teil "2">', True, "noindex, nofollow"),
    ],
)
def test_pp_page_metadata(client, site_root, show_seo_title, episode_seo_title, noindex, robots):
    show, owner = add_show(site_root, seo_title=show_seo_title, noindex=noindex)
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


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_pages_share_the_title_contract(client, site_root, theme):
    # pp and bootstrap5 give posts and episodes the same title.
    show, owner = add_show(site_root, theme=theme)
    show.add_child(instance=Post(title="Ein Beitrag", slug="beitrag", seo_title="Beitrag & mehr", owner=owner))
    show.add_child(instance=Episode(title="Testfolge", slug="testfolge", owner=owner))

    for path, expected_title in [
        ("/show/beitrag/", "Beitrag & mehr (python-podcast)"),
        ("/show/testfolge/", "Testfolge (python-podcast)"),
        ("/show/", show.title),
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert_page_chrome(*parse(response), expected_title)


@pytest.mark.django_db
def test_pp_header_footer_and_description(client, site_root):
    show, owner = add_show(site_root, search_description="Ein Podcast über Python")
    show.add_child(instance=Episode(title="Python und list<T>", slug="testfolge", owner=owner))

    for path, description in [("/show/", "Ein Podcast über Python"), ("/show/testfolge/", "Python und list<T>")]:
        soup, _content = parse(client.get(path))
        assert [tag["content"] for tag in soup.head.select('meta[name="description"]')] == [description]
        # Site chrome stays outside the swap target of enhanced navigation.
        assert soup.select_one("#paging-area header.pp-site-header, #paging-area footer.pp-site-footer") is None
        assert [a.get_text() for a in soup.select("header.pp-site-header a")] == ["Python Podcast"]
        footer_links = {a.get_text(): a["href"] for a in soup.select("footer.pp-site-footer a")}
        assert footer_links == {
            "Zur Sendung": "/",
            "Impressum": "/impressum/",
            "Datenschutz": "/datenschutzerklaerung/",
        }
        assert len(soup.select("footer")) == 1
        assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == ["pp-v3"]


def feed_alternates(response):
    assert response.status_code == 200
    head = BeautifulSoup(response.content, "html.parser").head
    return [(tag["type"], tag["href"]) for tag in head.select('link[rel~="alternate"]')]


PODCAST_ALTERNATES = [
    ("application/rss+xml", "http://testserver/show/feed/podcast/mp3/rss.xml"),
    ("application/rss+xml", "http://testserver/show/feed/podcast/m4a/rss.xml"),
    ("application/rss+xml", "http://testserver/show/feed/rss.xml"),
    ("application/atom+xml", "http://testserver/show/feed/atom.xml"),
]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_pages_announce_the_podcast_feeds_first(client, site_root, theme):
    # A podcast app given the site address takes the first alternate link:
    # the MP3 podcast feed, not the blog feed without enclosures.
    show, owner = add_show(site_root, theme=theme)
    show.add_child(instance=Post(title="Ein Beitrag", slug="beitrag", owner=owner))
    show.add_child(instance=Episode(title="Testfolge", slug="testfolge", owner=owner))

    paths = ["/show/", "/show/beitrag/", "/show/testfolge/"]
    if theme == "bootstrap5":
        # pp has no subscribe page of its own; django-cast renders it in plain.
        paths.append("/show/feed/")
    for path in paths:
        assert feed_alternates(client.get(path)) == PODCAST_ALTERNATES, path

    head = BeautifulSoup(client.get("/show/").content, "html.parser").head
    titles = [tag["title"] for tag in head.select('link[rel~="alternate"]')]
    assert titles == [
        "Folgen & Gäste (Podcast, MP3)",
        "Folgen & Gäste (Podcast, M4A)",
        "Folgen & Gäste (Blog, RSS)",
        "Folgen & Gäste (Blog, Atom)",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_blog_pages_announce_only_the_blog_feeds(client, site_root, theme):
    owner = UserFactory()
    site_root.root_page.add_child(instance=Blog(title="Notizen", slug="notizen", template_base_dir=theme, owner=owner))

    assert feed_alternates(client.get("/notizen/")) == [
        ("application/rss+xml", "http://testserver/notizen/feed/rss.xml"),
        ("application/atom+xml", "http://testserver/notizen/feed/atom.xml"),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_flat_pages_announce_no_feeds(client, site_root, theme):
    assert feed_alternates(client.get("/impressum/", {"template_base_dir": theme})) == []


@pytest.mark.django_db
def test_pp_blog_header_links_the_podcast_feed_in_german(client, site_root):
    add_show(site_root)

    header = BeautifulSoup(client.get("/show/").content, "html.parser").select_one("#paging-area .blog-index-header")
    assert [h2.get_text() for h2 in header.select("h2")][:2] == ["Beschreibung", "Abonnieren"]
    assert {a.get_text(): a["href"] for a in header.select(".pp-feeds a")} == {
        "Podcast-Feed (MP3)": "http://testserver/show/feed/podcast/mp3/rss.xml",
        "Alle Feeds und Podcast-Apps": "/show/feed/",
    }


@pytest.mark.django_db
def test_pp_blog_header_links_the_feed_of_a_blog(client, site_root):
    owner = UserFactory()
    site_root.root_page.add_child(instance=Blog(title="Notizen", slug="notizen", template_base_dir="pp", owner=owner))

    header = BeautifulSoup(client.get("/notizen/").content, "html.parser").select_one(".blog-index-header")
    assert {a.get_text(): a["href"] for a in header.select(".pp-feeds a")} == {
        "RSS-Feed": "http://testserver/notizen/feed/rss.xml"
    }


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_restricted_show_announces_no_feeds(client, site_root, theme):
    # The feed routes answer 404 for shows with view restrictions, also to a
    # visitor who may read the show itself.
    show, owner = add_show(site_root, theme=theme)
    show.add_child(instance=Episode(title="Testfolge", slug="testfolge", owner=owner))
    PageViewRestriction.objects.create(page=show, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(owner)

    for path in ["/show/", "/show/testfolge/"]:
        response = client.get(path)
        assert feed_alternates(response) == [], path
        assert BeautifulSoup(response.content, "html.parser").select(".pp-feeds") == []
    assert client.get("/show/feed/podcast/mp3/rss.xml").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_with_ambiguous_slug_announces_no_feeds(client, site_root, theme):
    # The feed routes look the slug up on the site and answer 404 when two
    # live blogs share it.
    show, owner = add_show(site_root, theme=theme)
    other = site_root.root_page.add_child(instance=Page(title="Andere", slug="other"))
    other.add_child(instance=Podcast(title="Doppelt", slug="show", template_base_dir=theme, owner=owner))

    assert feed_alternates(client.get("/show/")) == []
    assert client.get("/show/feed/podcast/mp3/rss.xml").status_code == 404


@pytest.mark.django_db
def test_feeds_of_another_blog_with_the_same_slug_are_not_announced(site_root):
    # The feed routes find the live blog with the slug; a page of an
    # unpublished show with that slug must not announce its feeds.
    owner = UserFactory()
    site_root.root_page.add_child(instance=Blog(title="Live", slug="show", owner=owner))
    other = site_root.root_page.add_child(instance=Page(title="Andere", slug="other"))
    draft = other.add_child(instance=Podcast(title="Entwurf", slug="show", owner=owner, live=False))
    request = RequestFactory().get("/other/show/")

    assert render_to_string("cast/_feed_alternates.html", {"blog": draft}, request=request).strip() == ""


@pytest.mark.django_db
def test_show_with_unicode_slug_announces_its_feeds(client, site_root):
    owner = UserFactory()
    show = site_root.root_page.add_child(instance=Podcast(title="Über uns", slug="über-uns", owner=owner))
    request = RequestFactory().get("/newsletter/")

    html = render_to_string("cast/_feed_alternates.html", {"blog": show}, request=request)

    links = [urlsplit(link["href"]).path for link in BeautifulSoup(html, "html.parser").find_all("link")]
    assert len(links) == 4
    for path in links:
        assert path.startswith("/%C3%BCber-uns/feed/")
        assert client.get(path).status_code == 200, path


@pytest.mark.django_db
@pytest.mark.parametrize("theme", [*THEMES, "plain"])
@pytest.mark.parametrize(
    ("path", "expected_title"),
    [
        ("/impressum/", "Impressum (python-podcast)"),
        ("/about/", "Über uns (python-podcast)"),
        ("/datenschutzerklaerung/", "Datenschutzerklärung (python-podcast)"),
    ],
)
def test_flat_pages_have_a_title(client, site_root, theme, path, expected_title):
    response = client.get(path, {"template_base_dir": theme})
    assert response.status_code == 200
    soup, content = parse(response)
    assert_page_chrome(soup, content, expected_title)
    assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == [NAVIGATION_ASSETS[theme]]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("template_name", "expected_title"),
    [
        ("cast/pp/400.html", "Ungültige Anfrage (python-podcast)"),
        ("cast/pp/403.html", "Zugriff verweigert (python-podcast)"),
        ("cast/pp/403_csrf.html", "Anfrage abgelehnt (python-podcast)"),
        ("cast/pp/404.html", "Seite nicht gefunden (python-podcast)"),
    ],
)
def test_pp_error_pages_have_a_title(site_root, template_name, expected_title):
    request = RequestFactory().get("/irgendwo/")
    assert_page_chrome(*parse(render_to_string(template_name, request=request)), expected_title)


@pytest.mark.django_db
def test_pp_server_error_page_renders_without_context(site_root):
    # Django renders 500.html without a request or context processors.
    assert_page_chrome(*parse(render_to_string("cast/pp/500.html")), "Serverfehler (python-podcast)")


@pytest.mark.django_db
def test_pp_site_serves_its_404_page(client, site_root):
    TemplateBaseDirectory.objects.update_or_create(site=site_root, defaults={"name": "pp"})
    response = client.get("/gibt-es-nicht/")
    assert response.status_code == 404
    assert_page_chrome(*parse(response), "Seite nicht gefunden (python-podcast)")


@pytest.mark.django_db
@pytest.mark.parametrize("theme", [*THEMES, "plain"])
def test_rate_limit_page_uses_the_active_theme(site_root, theme):
    request = RequestFactory().get("/accounts/login/", {"template_base_dir": theme})
    response = respond_429(request)
    assert response.status_code == 429
    soup, content = parse(response)
    assert_page_chrome(soup, content, "Zu viele Anfragen (python-podcast)")
    assert "Bitte wartet einen Moment" in soup.get_text()
    assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == [NAVIGATION_ASSETS[theme]]


@pytest.mark.django_db
def test_flat_pages_fall_back_to_a_usable_site_theme(client, site_root):
    # Neither the active theme nor the site default can hold the page: bootstrap5.
    TemplateBaseDirectory.objects.update_or_create(site=site_root, defaults={"name": "plain"})
    soup, content = parse(client.get("/impressum/"))
    assert_page_chrome(soup, content, "Impressum (python-podcast)")
    assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == ["bootstrap5-v2"]


@pytest.mark.django_db
def test_flat_pages_have_a_title_in_the_react_layout(client, site_root):
    response = client.get("/impressum/", {"theme": "react"})
    soup, content = parse(response)
    assert 'class="cr-row cr-page"' in content  # cast-react's page layout
    assert_page_chrome(soup, content, "Impressum (python-podcast)")
    assert "verantwortlich" in soup.select_one('meta[name="description"]')["content"]
    assert [heading.name for heading in soup.main.select("h1, h2, h3")] == ["h1", "h2", "h2"]


@pytest.mark.django_db
def test_flat_pages_have_a_title_in_the_svelte_theme(client, site_root):
    soup, content = parse(client.get("/impressum/", {"theme": "svelte"}))
    assert soup.body["data-sv-page"] == "svelte"
    assert_page_chrome(soup, content, "Impressum (python-podcast)")


def card(response):
    """og/twitter properties and JSON-LD blocks in the head of a response."""
    assert response.status_code == 200
    head = BeautifulSoup(response.content, "html.parser").head
    meta = {}
    for tag in head.select('meta[property^="og:"], meta[name^="twitter:"]'):
        key = tag.get("property") or tag["name"]
        assert key not in meta, key
        meta[key] = tag["content"]
    json_ld = [json.loads(tag.string) for tag in head.select('script[type="application/ld+json"]')]
    return meta, json_ld


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_list_has_a_website_card_and_podcast_series(client, site_root, theme):
    cover = Image.objects.create(title="Cover", file=get_test_image_file(filename="cover.png", size=(1400, 1400)))
    show, owner = add_show(
        site_root,
        theme=theme,
        search_description="Ein Podcast über Python",
        author="Jochen & Dominik",
        cover_image=cover,
        cover_alt_text="Logo der Sendung",
    )
    for num in range(7):  # two pages of five posts
        show.add_child(instance=Post(title=f"Beitrag {num}", slug=f"beitrag-{num}", owner=owner))

    meta, json_ld = card(client.get("/show/", {"utm_source": "test"}))

    image_url = meta["og:image"]
    assert image_url.startswith("http://testserver/") and image_url.endswith(".jpg")
    assert "format-jpeg" in image_url
    assert meta == {
        "twitter:card": "summary_large_image",
        "twitter:title": "Folgen & Gäste",
        "twitter:description": "Ein Podcast über Python",
        "twitter:image": image_url,
        "twitter:image:alt": "Logo der Sendung",
        "og:type": "website",
        "og:url": "http://testserver/show/",
        "og:title": "Folgen & Gäste",
        "og:description": "Ein Podcast über Python",
        "og:site_name": "Folgen & Gäste",
        "og:image": image_url,
        "og:image:type": "image/jpeg",
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:alt": "Logo der Sendung",
    }
    assert json_ld == [
        {
            "@context": "https://schema.org",
            "@type": "PodcastSeries",
            "name": "Folgen & Gäste",
            "description": "Ein Podcast über Python",
            "url": "http://testserver/show/",
            "webFeed": "http://testserver/show/feed/podcast/mp3/rss.xml",
            "image": image_url,
            "author": {"@type": "Person", "name": "Jochen & Dominik"},
        }
    ]

    # Follow-up pages share the card under their own URL, without the series.
    meta, json_ld = card(client.get("/show/", {"page": "2"}))
    assert meta["og:url"] == "http://testserver/show/?page=2"
    assert meta["og:image"] == image_url
    assert json_ld == []


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_card_without_cover_falls_back_to_the_description(client, site_root, theme):
    show, _owner = add_show(
        site_root,
        theme=theme,
        seo_title="Das Archiv",
        description='<p title="A > B">Über Python &amp; <b>mehr</b>.</p><p>Jeden Monat<br/>neu.</p>',
    )

    meta, json_ld = card(client.get("/show/"))

    assert meta["twitter:card"] == "summary"
    assert "og:image" not in meta and "twitter:image" not in meta
    assert meta["og:title"] == meta["twitter:title"] == "Das Archiv"
    description = "Über Python & mehr. Jeden Monat neu."
    assert meta["og:description"] == description
    assert [(item["name"], item["description"]) for item in json_ld] == [("Folgen & Gäste", description)]
    assert "image" not in json_ld[0] and "author" not in json_ld[0]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_list_survives_an_error_of_the_media_storage(client, site_root, theme, monkeypatch):
    class StorageError(Exception):
        """Like botocore's errors, no ``OSError``."""

    def fail(*args, **kwargs):
        raise StorageError("403")

    cover = Image.objects.create(title="Cover", file=get_test_image_file(filename="cover.png"))
    add_show(site_root, theme=theme, cover_image=cover)
    monkeypatch.setattr(Image, "get_rendition", fail)

    meta, json_ld = card(client.get("/show/"))

    assert meta["twitter:card"] == "summary"
    assert "og:image" not in meta and "image" not in json_ld[0]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_show_list_survives_a_storage_error_of_a_card_picture(client, site_root, theme, settings, monkeypatch):
    class StorageError(Exception):
        """Like botocore's errors, no ``OSError``."""

    def fail(*args, **kwargs):
        raise StorageError("403")

    settings.PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = True
    settings.CAST_AUDIO_PLAYER = "custom"
    show, owner = add_show(site_root, theme=theme)
    cover = Image.objects.create(title="Cover", file=get_test_image_file(filename="cover.png"))
    poster = cover.get_rendition(PODLOVE_POSTER_RENDITION_SPEC)
    audio = Audio(user=owner, title="Testfolge", duration=timedelta(seconds=60))
    audio.save(duration=False, cache_file_sizes=False)
    show.add_child(
        instance=Episode(
            title="Testfolge",
            slug="testfolge",
            owner=owner,
            podcast_audio=audio,
            cover_image=cover,
            body=[("overview", [("audio", audio.pk)])],
        )
    )
    # The poster of the player is stored, the small picture of the card is not.
    monkeypatch.setattr(cover.file.storage.__class__, "_open", fail)

    for _view in range(2):
        response = client.get("/show/")

        assert response.status_code == 200
        soup, _content = parse(response)
        assert [img["src"] for img in soup.select("img.cast-play-card__poster")] == [f"http://testserver{poster.url}"]


@pytest.mark.django_db
@pytest.mark.parametrize("theme", THEMES)
def test_blog_list_has_a_card_without_podcast_series(client, site_root, theme):
    owner = UserFactory()
    site_root.root_page.add_child(instance=Blog(title="Notizen", slug="notizen", template_base_dir=theme, owner=owner))

    meta, json_ld = card(client.get("/notizen/"))

    assert meta["og:type"] == "website"
    assert meta["og:url"] == "http://testserver/notizen/"
    assert meta["og:description"] == "Notizen"
    assert json_ld == []


@pytest.mark.django_db
def test_podcast_series_json_ld_cannot_close_its_script(client, site_root):
    add_show(site_root, theme="bootstrap5", search_description="</script><script>alert(1)</script> & mehr")

    content = client.get("/show/").content.decode()

    assert "</script><script>alert(1)" not in content
    assert "\\u003C/script\\u003E" in content
    _meta, json_ld = card(client.get("/show/"))
    assert json_ld[0]["description"] == "</script><script>alert(1)</script> & mehr"


@pytest.mark.django_db
@pytest.mark.parametrize("theme", [*THEMES, "plain"])
def test_about_page_has_a_description(client, site_root, theme):
    soup, _content = parse(client.get("/about/", {"template_base_dir": theme}))

    descriptions = [tag["content"] for tag in soup.head.select('meta[name="description"]')]
    assert descriptions == [
        "Das sind Jochen & Dominik, Freelancer im Bereich Data Science und passionierte Pythonistas. "
        "Wir machen den Podcast „just for fun“."
    ]
    assert soup.head.select('link[rel~="canonical"]') == []


@pytest.mark.django_db
@pytest.mark.parametrize("theme", ["react", "svelte"])
def test_about_page_has_a_description_in_the_app_themes(client, site_root, theme):
    soup, _content = parse(client.get("/about/", {"theme": theme}))

    descriptions = [tag["content"] for tag in soup.head.select('meta[name="description"]')]
    assert len(descriptions) == 1 and descriptions[0].startswith("Das sind Jochen & Dominik")


@pytest.mark.django_db
@pytest.mark.parametrize("theme", [*THEMES, "vue", "react", "svelte", "webcomponents"])
@pytest.mark.parametrize("path", ["/impressum/", "/datenschutzerklaerung/"])
def test_legal_pages_have_a_description_and_skip_no_heading_level(client, site_root, theme, path, monkeypatch):
    # The test settings know no bundle of the Vue theme.
    for name in ("generate_vite_asset", "generate_vite_asset_url", "generate_vite_ws_client"):
        monkeypatch.setattr(DjangoViteAssetLoader, name, lambda *args, **kwargs: "")

    soup, _content = parse(client.get(path, {"theme": theme}))

    descriptions = [tag["content"] for tag in soup.head.select('meta[name="description"]')]
    assert len(descriptions) == 1 and descriptions[0]
    levels = [int(tag.name[1]) for tag in soup.main.select("h1, h2, h3, h4, h5, h6")]
    assert levels[0] == 1 and levels.count(1) == 1
    assert all(level <= before + 1 for before, level in zip(levels, levels[1:]))


@pytest.mark.django_db
def test_pp_list_and_episode_speak_german(client, site_root):
    show, owner = add_show(site_root)
    for number in range(12):
        show.add_child(instance=Episode(title=f"Folge {number}", slug=f"folge-{number}", owner=owner))

    soup, _ = parse(client.get("/show/"))
    labels = [label.get_text(strip=True) for label in soup.select('form[method="get"] label')]
    assert labels == ["Suchen:", "Datum:", "Zeitraum:", "Sortierung:"]
    assert soup.select_one('form[method="get"] button').get_text(strip=True) == "Filtern"
    navigation = soup.select(".cast-page-navigation")
    assert [tag["aria-label"] for tag in navigation] == ["Seitennavigation oben", "Seitennavigation unten"]
    items = [item.get_text(strip=True) for item in navigation[0].select("li")]
    assert (items[0], items[-1]) == ("Zurück", "Weiter")
    assert soup.select_one('form[action$="/select-theme/"] input[type="submit"]')["value"] == "Auswählen"

    soup, _ = parse(client.get("/show/folge-1/"))
    assert "Zurück zur Übersicht" in [link.get_text(strip=True) for link in soup.select("main a")]


@pytest.mark.django_db
def test_pp_list_says_when_nothing_was_found(client, site_root):
    show, owner = add_show(site_root)
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=owner))
    message = "Keine Folgen oder Beiträge gefunden."

    assert message not in client.get("/show/").content.decode()
    assert message in client.get("/show/", {"search": "gibtsnicht"}).content.decode()


@pytest.mark.django_db
def test_bootstrap5_menu_button_has_a_german_name(client, site_root):
    add_show(site_root, theme="bootstrap5")
    soup, _ = parse(client.get("/show/"))
    assert soup.select_one(".navbar-toggler")["aria-label"] == "Navigation ein-/ausblenden"


@pytest.mark.django_db
def test_pp_filter_form_keeps_date_and_ordering_for_the_next_submit(client, site_root):
    show, owner = add_show(site_root)
    show.add_child(instance=Episode(title="Folge", slug="folge", owner=owner))
    query = {"search": "", "date_after": "2020-01-02", "date_before": "2099-03-04", "o": "-visible_date"}

    def submitted(params):
        """What the browser would send for the form on the page of these filters."""
        soup, _ = parse(client.get("/show/", params))
        form = soup.select_one('form[method="get"]:has([name="o"])')
        fields = {field["name"]: field.get("value", "") for field in form.select("input[name]")}
        options = form.select('select[name="o"] option')
        chosen = [option for option in options if option.has_attr("selected")] or options[:1]
        assert len(chosen) == 1
        return {name: fields[name] for name in ("search", "date_after", "date_before")} | {"o": chosen[0]["value"]}

    assert submitted(query) == query
    assert submitted(query | {"o": "visible_date"}) == query | {"o": "visible_date"}
    assert submitted({}) == {"search": "", "date_after": "", "date_before": "", "o": ""}

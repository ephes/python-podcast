import pytest
from allauth.core.ratelimit import respond_429
from bs4 import BeautifulSoup
from cast.models import Blog, Episode, Podcast, Post, TemplateBaseDirectory
from django.template.loader import render_to_string
from django.test import RequestFactory
from django_vite.core.asset_loader import DjangoViteAssetLoader
from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Collection, Locale, Page, PageViewRestriction, Site

from python_podcast.users.tests.factories import UserFactory

THEMES = ["pp", "bootstrap5"]
# The plain base has no text-only title and no content block: the flat pages
# and the 429 page fall back to the site default (bootstrap5 here).
NAVIGATION_ASSETS = {"pp": "pp-v2", "bootstrap5": "bootstrap5-v1", "plain": "bootstrap5-v1"}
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
        assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == ["pp-v2"]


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
def test_show_with_unicode_slug_gets_no_feed_links(site_root):
    # Wagtail allows Unicode slugs, the feed routes only ASCII ones. The pp
    # newsletter pages of such a show must still render.
    owner = UserFactory()
    show = site_root.root_page.add_child(instance=Podcast(title="Über uns", slug="über-uns", owner=owner))
    request = RequestFactory().get("/newsletter/")

    assert render_to_string("cast/_feed_alternates.html", {"blog": show}, request=request).strip() == ""
    show.slug = "ueber-uns"
    show.save()
    assert render_to_string("cast/_feed_alternates.html", {"blog": show}, request=request).count("<link") == 4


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
    assert [tag["content"] for tag in soup.select('meta[name="cast-navigation-assets"]')] == ["bootstrap5-v1"]


@pytest.mark.django_db
def test_flat_pages_have_a_title_in_the_react_layout(client, site_root):
    response = client.get("/impressum/", {"theme": "react"})
    soup, content = parse(response)
    assert "cr-page-content" in content  # cast-react's server-rendered page layout
    assert_page_chrome(soup, content, "Impressum (python-podcast)")

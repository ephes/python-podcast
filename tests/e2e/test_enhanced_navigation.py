"""Browser tests for the enhanced-navigation JavaScript in persistent-player.js.

The repository has no JavaScript test runner; its JavaScript is exercised by the
Playwright e2e suite. These tests keep to that harness but need no Django, no
database and no Vite build: a throwaway stdlib HTTP server hands the real
``persistent-player.js`` (source and committed minified build) to a real browser
together with fixture pages that redirect, stall or change between requests.
A second server on another port plays the foreign origin.

Run with ``just test-e2e`` (they carry the ``e2e`` marker like the other browser
tests).
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

STATIC_JS = Path(__file__).resolve().parents[2] / "python_podcast" / "static" / "js"
NAV_HEADER = "X-Cast-Enhanced-Nav"
# Deadline the fixture pages configure via data-cast-nav-timeout-ms.
NAV_TIMEOUT_MS = 600
# Longer than the deadline: "nothing happened" assertions wait this long.
SETTLE_MS = NAV_TIMEOUT_MS + 600


def _page_html(
    marker: str,
    script: str,
    *,
    links: dict[str, str] | None = None,
    title_lang: str = "",
    head: str = "",
    chrome: str = "",
    content: str = "",
) -> bytes:
    anchors = "".join(f'<a id="{link_id}" href="{href}">{link_id}</a>' for link_id, href in (links or {}).items())
    title_attributes = f' lang="{title_lang}"' if title_lang else ""
    return f"""<!doctype html>
<html><head><meta name="cast-navigation-assets" content="fixture-v1">
<meta charset="utf-8"><title{title_attributes}>{marker}</title>{head}</head>
<body>
{chrome}<div id="cast-persistent-player" data-cast-nav-timeout-ms="{NAV_TIMEOUT_MS}">
  <audio id="fixture-audio" src="/audio.wav" loop></audio>
</div>
<div id="paging-area">
  <h1>{marker}</h1>
  <p id="marker">{marker}</p>{content}
  {anchors}
  <a id="relative-page-2" href="?page=2">page 2</a>
  <div style="height: 1400px"></div>
  <h2 id="comments">Comments</h2>
  <h2 id="café">Encoded destination</h2>
  <a name="legacy">Named destination</a>
  <div style="height: 1400px"></div>
</div>
<script src="/js/{script}"></script>
</body></html>""".encode()


def _feed_alternates(prefix: str) -> str:
    return (
        f'<link rel="alternate" type="application/rss+xml" title="mp3" href="{prefix}mp3.xml">'
        f'<link rel="alternate" type="application/atom+xml" title="atom" href="{prefix}atom.xml">'
    )


# The dialog finds its button when it is connected, as cast-bootstrap5's does.
SEARCH_DIALOG = """
<search-dialog hidden>dialog</search-dialog>"""
SEARCH_DIALOG_SCRIPT = """
customElements.define('search-dialog', class extends HTMLElement {
  connectedCallback() {
    const trigger = document.querySelector('[data-cast-search-trigger]');
    if (trigger) trigger.addEventListener('click', () => { this.hidden = false; });
  }
});
"""


def _navigation_bar(path: str, *, search: bool) -> str:
    """The parts of the bootstrap5 bar that depend on the page: search button and theme menu."""
    trigger = '<li><button type="button" data-cast-search-trigger>search</button></li>' if search else ""
    return f"""<ul class="cast-nav-actions">{trigger}<li><form action="/select-theme/">
  <input type="hidden" name="template_base_dir" value="bootstrap5">
  <input type="hidden" name="next" value="{path}"></form></li></ul>
"""


def _silent_wav(seconds: int = 30, rate: int = 8000) -> bytes:
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(1)
        wav.setframerate(rate)
        wav.writeframes(b"\x80" * rate * seconds)
    return buffer.getvalue()


class _Site:
    """State shared between a fixture server and the test."""

    def __init__(self, script: str):
        self.script = script
        self.requests: list[tuple[str, bool]] = []  # (path, sent the enhanced-nav header)
        self.redirects: dict[str, str] = {}
        self.release = threading.Event()  # set at teardown to free stalled handlers
        self.foreign_base = ""
        self.lock = threading.Lock()

    def seen(self, path: str, *, enhanced: bool) -> int:
        with self.lock:
            return self.requests.count((path, enhanced))


LINKS = {
    "to-b": "/page/b",
    "to-fragment": "/page/b#comments",
    "to-missing-fragment": "/page/b#absent",
    "to-encoded-fragment": "/page/b#caf%C3%A9",
    "to-named-fragment": "/page/b#legacy",
    "to-c": "/page/c",
    "to-old": "/old",
    "to-public-redirect": "/redirect/public",
    "to-login-redirect": "/redirect/login",
    "to-admin-redirect": "/redirect/admin",
    "to-foreign-redirect": "/redirect/foreign",
    "to-stall": "/stall",
    "to-stall-body": "/stall-body",
}


def _make_handler(site: _Site, *, foreign: bool):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep pytest output quiet
            pass

        def _send(self, body: bytes, content_type: str = "text/html; charset=utf-8", status: int = 200, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, location: str):
            self._send(b"", status=302, headers={"Location": location})

        def _cors(self) -> dict[str, str]:
            return {
                # A redirected cross-origin request carries "Origin: null".
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": NAV_HEADER,
            }

        def do_OPTIONS(self):
            self._send(b"", status=204, headers=self._cors())

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            enhanced = self.headers.get(NAV_HEADER) == "1"
            with site.lock:
                site.requests.append((("foreign:" if foreign else "") + path, enhanced))
                redirect_to = site.redirects.get(path)

            if foreign:
                # CORS-readable and carrying the swap target: only the final-URL
                # check keeps it out of the document.
                self._send(_page_html("FOREIGN PAGE", site.script), headers=self._cors())
                return
            if redirect_to:
                self._redirect(redirect_to)
            elif path.startswith("/js/"):
                self._send((STATIC_JS / path.removeprefix("/js/")).read_bytes(), "text/javascript")
            elif path == "/audio.wav":
                self._send(_silent_wav(), "audio/wav")
            elif path == "/lang/en":
                self._send(_page_html("EN PAGE", site.script, links=LINKS, title_lang="en"))
            elif path.startswith("/listen/"):
                self._send(_page_html("LISTEN PAGE", site.script, links=LINKS, head=_feed_alternates(path)))
            elif path.startswith("/bar/"):
                search = path == "/bar/list"
                self._send(
                    _page_html(
                        path.removeprefix("/bar/").upper() + " PAGE",
                        site.script,
                        links={"to-list": "/bar/list?date=2026", "to-episode": "/bar/episode"},
                        chrome=_navigation_bar(self.path, search=search),
                        content=SEARCH_DIALOG if search else "",
                    )
                )
            elif path == "/untitled":
                self._send(_page_html("UNTITLED", site.script, links=LINKS).replace(b"<title>UNTITLED</title>", b""))
            elif path.startswith("/page/") or path == "/old":
                self._send(_page_html(path.rsplit("/", 1)[-1].upper() + " PAGE", site.script, links=LINKS))
            elif path == "/redirect/public":
                self._redirect("/page/b")
            elif path == "/redirect/login":
                self._redirect("/accounts/login/")
            elif path == "/redirect/admin":
                self._redirect("/admin/")
            elif path == "/redirect/foreign":
                self._redirect(site.foreign_base + "/landing")
            elif path in ("/accounts/login/", "/admin/"):
                # Excluded routes that would be swappable if they were imported.
                self._send(_page_html("PRIVATE FORM", site.script))
            elif path in ("/stall", "/stall-body") and enhanced:
                if path == "/stall-body":
                    # Headers and the first bytes arrive, the rest never does.
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", "100000")
                    self.end_headers()
                    self.wfile.write(b"<!doctype html><html><body>")
                    self.wfile.flush()
                site.release.wait(30)
                self.close_connection = True
            elif path in ("/stall", "/stall-body"):
                # The full-load fallback (no enhanced-nav header) is answered.
                self._send(_page_html("STALL FALLBACK PAGE", site.script, links=LINKS))
            else:
                self._send(b"not found", "text/plain", status=404)

    return Handler


@contextmanager
def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


# The deployed asset is the minified build, so both files are exercised.
@pytest.fixture(params=["persistent-player.js", "persistent-player.min.js"])
def site(request):
    state = _Site(request.param)
    with _serve(_make_handler(state, foreign=False)) as base, _serve(_make_handler(state, foreign=True)) as foreign:
        state.base = base
        state.foreign_base = foreign
        try:
            yield state
        finally:
            state.release.set()


# Records, across full page loads, every document the navigation code parses or
# imports and every fetch it aborts. Installed before any page script runs.
INIT_SCRIPT = """
(() => {
  const parse = DOMParser.prototype.parseFromString;
  DOMParser.prototype.parseFromString = function (text, type) {
    window.__recordParsed(String(text));
    return parse.call(this, text, type);
  };
  const realFetch = window.fetch;
  window.__aborted = [];
  window.fetch = function (input, init) {
    if (init && init.signal) {
      init.signal.addEventListener("abort", () => window.__aborted.push(String(input)));
    }
    return realFetch.call(this, input, init);
  };
})();
"""


@pytest.fixture
def nav(page, site):
    """Open /page/a with playing audio and a token that a full load would clear."""
    parsed: list[str] = []
    page.expose_function("__recordParsed", lambda text: parsed.append(text))
    page.add_init_script(INIT_SCRIPT)
    page.goto(site.base + "/page/a")
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.evaluate("""async () => {
            window.__TOKEN = 'same-document';
            window.__audio = document.getElementById('fixture-audio');
            await window.__audio.play();
        }""")
    page.parsed = parsed
    return page


def _marker(page) -> str:
    return page.locator("#marker").inner_text()


def _same_document(page) -> bool:
    return page.evaluate("() => window.__TOKEN === 'same-document'")


def _audio_untouched(page) -> bool:
    return page.evaluate("""() => {
            const audio = document.getElementById('fixture-audio');
            return audio === window.__audio && !audio.paused && audio.src.endsWith('/audio.wav');
        }""")


def _path(page) -> str:
    return page.evaluate("() => location.pathname")


def _add_link(page, link_id: str, href: str) -> None:
    page.evaluate(
        """([id, href]) => {
            const link = document.createElement('a');
            link.id = id; link.href = href; link.textContent = id;
            document.getElementById('paging-area').prepend(link);
        }""",
        [link_id, href],
    )


def test_title_language_follows_the_destination(nav, site):
    # pp newsletter pages label a title in their fallback language; a swap
    # takes that label over with the text and drops it again on the next page.
    _add_link(nav, "to-en", "/lang/en")
    nav.locator("#to-en").click()
    nav.wait_for_function("() => document.title === 'EN PAGE'")
    assert _same_document(nav)
    assert nav.evaluate("() => document.querySelector('title').getAttribute('lang')") == "en"

    # Without a title the old text stays, and so does its language.
    _add_link(nav, "to-untitled", "/untitled")
    nav.locator("#to-untitled").click()
    nav.wait_for_function("() => document.querySelector('#marker').textContent === 'UNTITLED'")
    assert _same_document(nav)
    assert nav.evaluate("() => [document.title, document.querySelector('title').getAttribute('lang')]") == [
        "EN PAGE",
        "en",
    ]

    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.title === 'B PAGE'")
    assert _same_document(nav)
    assert nav.evaluate("() => document.querySelector('title').hasAttribute('lang')") is False


def _feed_alternates_in_head(page) -> list[str]:
    return page.evaluate("""() => Array.from(
            document.head.querySelectorAll('link[rel~="alternate"][type$="+xml"]'),
            (link) => link.getAttribute('href'))""")


def test_feed_alternates_follow_the_destination(nav, site):
    # Feed autodiscovery links describe the page they came with: a swap takes
    # the destination's set over and drops it on a page without feeds.
    assert _feed_alternates_in_head(nav) == []
    _add_link(nav, "to-feeds", "/listen/show/")
    nav.locator("#to-feeds").click()
    nav.wait_for_function("() => document.title === 'LISTEN PAGE'")
    assert _same_document(nav)
    assert _feed_alternates_in_head(nav) == ["/listen/show/mp3.xml", "/listen/show/atom.xml"]

    _add_link(nav, "to-other-feeds", "/listen/other/")
    nav.locator("#to-other-feeds").click()
    nav.wait_for_function("() => location.pathname === '/listen/other/'")
    nav.wait_for_function("() => document.querySelector('#to-other-feeds') === null")
    assert _feed_alternates_in_head(nav) == ["/listen/other/mp3.xml", "/listen/other/atom.xml"]

    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.title === 'B PAGE'")
    assert _same_document(nav)
    assert _feed_alternates_in_head(nav) == []


def _return_address(page) -> str:
    return page.locator('input[name="next"]').input_value()


def test_theme_menu_returns_to_the_shown_page(nav, site):
    nav.goto(site.base + "/bar/episode")
    nav.evaluate("() => { window.__TOKEN = 'same-document'; }")
    assert _return_address(nav) == "/bar/episode"
    nav.locator("#to-list").click()
    nav.wait_for_function("() => document.title === 'LIST PAGE'")
    assert _same_document(nav)
    assert _return_address(nav) == "/bar/list?date=2026"
    nav.go_back()
    nav.wait_for_function("() => document.title === 'EPISODE PAGE'")
    assert _same_document(nav)
    assert _return_address(nav) == "/bar/episode"


def test_theme_menu_returns_to_the_paginated_list(nav, site):
    # The fixture page of the pagination has no bar of its own.
    nav.evaluate(
        "bar => document.body.insertAdjacentHTML('afterbegin', bar)", _navigation_bar("/page/a", search=False)
    )
    _paginate_with_htmx(nav, site, "hx-push-url")
    nav.wait_for_function("() => document.querySelector('input[name=next]').value === '/page/a?page=2'")


def test_search_button_belongs_to_pages_with_a_search_dialog(nav, site):
    nav.goto(site.base + "/bar/episode")
    nav.evaluate(SEARCH_DIALOG_SCRIPT + "window.__TOKEN = 'same-document';")
    button = nav.locator("[data-cast-search-trigger]")
    assert button.count() == 0
    for _round in range(2):
        nav.locator("#to-list").click()
        nav.wait_for_function("() => document.title === 'LIST PAGE'")
        assert button.count() == 1
        button.click()
        assert nav.locator("search-dialog").is_visible()

        nav.locator("#to-episode").click()
        nav.wait_for_function("() => document.title === 'EPISODE PAGE'")
        assert button.count() == 0
    assert _same_document(nav)


# ---- final-origin guard -------------------------------------------------------


def test_allowed_public_redirect_swaps_once_and_keeps_audio(nav, site):
    nav.locator("#to-public-redirect").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")

    assert _marker(nav) == "B PAGE"
    assert _same_document(nav), "an allowed redirect must stay an enhanced navigation"
    assert _audio_untouched(nav)
    assert len(nav.parsed) == 1
    assert site.seen("/redirect/public", enhanced=True) == 1
    assert site.seen("/page/b", enhanced=False) == 0, "no full load expected"


@pytest.mark.parametrize(
    ("link", "final_path"),
    [("#to-login-redirect", "/accounts/login/"), ("#to-admin-redirect", "/admin/")],
)
def test_redirect_to_excluded_route_is_not_imported(nav, site, link, final_path):
    nav.locator(link).click()
    # The excluded destination is reached by a full document load ...
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")

    assert _path(nav) == final_path
    assert site.seen(final_path, enhanced=False) == 1
    # ... and its markup was never parsed or swapped in as public content.
    assert nav.parsed == []


def test_redirect_to_cors_readable_foreign_origin_is_not_imported(nav, site):
    nav.locator("#to-foreign-redirect").click()
    nav.wait_for_url(site.foreign_base + "/landing")

    assert site.seen("foreign:/landing", enhanced=True) == 1, "fixture must be CORS-readable"
    assert site.seen("foreign:/landing", enhanced=False) == 1, "expected one full navigation"
    assert nav.parsed == [], "foreign markup must never be parsed or imported"


def test_failure_while_applying_the_swap_falls_back_to_full_load(nav, site):
    # The response is fine, but recording it in history fails.
    nav.evaluate("() => { history.pushState = () => { throw new DOMException('denied', 'SecurityError'); }; }")
    nav.locator("#to-b").click()
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")

    # A full load repairs the half-applied swap: page and address agree again.
    assert _path(nav) == "/page/b"
    assert _marker(nav) == "B PAGE"
    assert site.seen("/page/b", enhanced=True) == 1
    assert site.seen("/page/b", enhanced=False) == 1


# ---- request deadline ----------------------------------------------------------


@pytest.mark.parametrize("link", ["#to-stall", "#to-stall-body"])
def test_stalled_response_falls_back_to_one_full_load(nav, site, link):
    path = nav.locator(link).get_attribute("href")
    nav.locator(link).click()
    # Bounded: the full-load fallback arrives although the fetch never finishes.
    nav.wait_for_function(
        "() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug",
        timeout=NAV_TIMEOUT_MS + 5000,
    )

    assert _marker(nav) == "STALL FALLBACK PAGE"
    assert _path(nav) == path
    nav.wait_for_timeout(SETTLE_MS)
    assert site.seen(path, enhanced=True) == 1
    assert site.seen(path, enhanced=False) == 1, "exactly one fallback navigation"
    assert nav.parsed == []


@pytest.mark.parametrize("callback", ["cleanup", "process"])
def test_swap_callback_navigation_keeps_its_deadline(nav, site, callback):
    nav.evaluate(
        """callback => {
        const startNext = () => document.querySelector('#to-stall').click();
        document.addEventListener('focusin', event => {
            if (event.target.matches('#paging-area h1')) {
                sessionStorage.setItem('focusedRetiredHeading', 'true');
            }
        });
        window.htmx = {
            swap(node) {
                if (callback === 'cleanup') startNext();
                node.remove();
            },
            process() {
                if (callback === 'process') startNext();
            }
        };
    }""",
        callback,
    )
    nav.locator("#to-b").click()
    nav.wait_for_function(
        "() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug",
        timeout=NAV_TIMEOUT_MS + 2000,
    )
    assert _path(nav) == "/stall"
    assert _marker(nav) == "STALL FALLBACK PAGE"
    assert site.seen("/stall", enhanced=True) == 1
    assert site.seen("/stall", enhanced=False) == 1
    assert site.seen("/page/b", enhanced=False) == 0
    assert nav.evaluate("sessionStorage.getItem('focusedRetiredHeading')") is None


@pytest.mark.parametrize("link", ["#to-stall", "#to-stall-body"])
def test_superseded_navigation_is_aborted_without_fallback(nav, site, link):
    path = nav.locator(link).get_attribute("href")
    nav.locator(link).click()
    # Wait until the stalled request really is in flight, then navigate again.
    for _ in range(50):
        if site.seen(path, enhanced=True):
            break
        nav.wait_for_timeout(20)
    nav.locator("#to-b").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")

    # Past the first navigation's deadline: its abort must not navigate away.
    nav.wait_for_timeout(SETTLE_MS)
    assert _marker(nav) == "B PAGE"
    assert _path(nav) == "/page/b"
    assert _same_document(nav), "the superseded navigation must not trigger a full load"
    assert _audio_untouched(nav)
    assert site.seen(path, enhanced=False) == 0
    assert nav.evaluate("() => window.__aborted") == [site.base + path]


# ---- popstate final-URL reconciliation ----------------------------------------


def test_popstate_to_redirecting_entry_replaces_its_url(nav, site):
    nav.locator("#to-old").click()
    nav.wait_for_function("() => location.pathname === '/old'")
    nav.locator("#to-c").click()
    nav.wait_for_function("() => location.pathname === '/page/c'")
    history_length = nav.evaluate("() => history.length")

    # The old route has moved since the history entry was created.
    with site.lock:
        site.redirects["/old"] = "/page/new"
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'NEW PAGE'")

    # The displayed page and the address agree, on the SAME history entry.
    nav.wait_for_function("() => location.pathname === '/page/new'")
    assert nav.evaluate("() => history.length") == history_length
    assert nav.evaluate("() => history.state") == {"castNav": True}
    assert nav.evaluate("() => document.getElementById('relative-page-2').href") == site.base + "/page/new?page=2"
    assert _same_document(nav)
    assert _audio_untouched(nav)

    # Forward depth is preserved: no entry was pushed on top of the corrected one.
    nav.evaluate("() => history.forward()")
    nav.wait_for_function("() => location.pathname === '/page/c'")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'C PAGE'")
    assert nav.evaluate("() => history.length") == history_length
    assert _same_document(nav)


def test_popstate_without_redirect_leaves_history_alone(nav, site):
    nav.locator("#to-b").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    history_length = nav.evaluate("() => history.length")
    nav.evaluate("""() => {
            window.__replaced = 0;
            const replace = history.replaceState;
            history.replaceState = function () { window.__replaced += 1; return replace.apply(this, arguments); };
        }""")

    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'A PAGE'")

    assert _path(nav) == "/page/a"
    assert nav.evaluate("() => window.__replaced") == 0
    assert nav.evaluate("() => history.length") == history_length
    assert _audio_untouched(nav)


def test_popstate_to_entry_now_redirecting_to_excluded_route_uses_full_load(nav, site):
    nav.locator("#to-old").click()
    nav.wait_for_function("() => location.pathname === '/old'")
    nav.locator("#to-c").click()
    nav.wait_for_function("() => location.pathname === '/page/c'")

    with site.lock:
        site.redirects["/old"] = "/accounts/login/"
    parsed_before = len(nav.parsed)
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")

    assert _path(nav) == "/accounts/login/"
    assert len(nav.parsed) == parsed_before, "the login page must not be imported"


# ---- fragment destinations ----------------------------------------------------


@pytest.mark.parametrize(
    ("link", "fragment", "selector"),
    [
        ("#to-fragment", "#comments", "#comments"),
        ("#to-encoded-fragment", "#caf%C3%A9", "#café"),
        ("#to-named-fragment", "#legacy", 'a[name="legacy"]'),
    ],
)
def test_cross_page_fragment_scrolls_focuses_and_keeps_audio(nav, site, link, fragment, selector):
    nav.locator(link).click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    assert nav.evaluate("() => location.hash") == fragment
    assert _same_document(nav)
    assert _audio_untouched(nav)
    assert nav.locator(selector).evaluate("el => el === document.activeElement")
    box = nav.locator(selector).bounding_box()
    # Fractional layout positions can round slightly above zero after scrolling.
    assert box["y"] + box["height"] > 0
    assert box["y"] < nav.evaluate("() => innerHeight")
    assert nav.evaluate("() => scrollY") > 0
    assert site.seen("/page/b", enhanced=True) == 1


def test_missing_fragment_keeps_url_and_uses_heading_top_fallback(nav, site):
    nav.locator("#to-missing-fragment").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    assert nav.evaluate("() => location.hash") == "#absent"
    assert nav.evaluate("() => scrollY") == 0
    assert nav.locator("h1").evaluate("el => el === document.activeElement")
    assert _same_document(nav) and _audio_untouched(nav)


def test_fragment_survives_back_and_forward(nav, site):
    nav.locator("#to-fragment").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    nav.locator("#to-c").click()
    nav.wait_for_function("() => location.pathname === '/page/c'")
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    assert nav.evaluate("() => location.hash") == "#comments"
    assert nav.locator("#comments").evaluate("el => el === document.activeElement")
    nav.evaluate("() => history.forward()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'C PAGE'")
    assert nav.evaluate("() => location.hash") == ""
    assert _same_document(nav) and _audio_untouched(nav)


@pytest.mark.parametrize("redirect_fragment", ["", "#café", "#"])
def test_fragment_redirect_uses_native_inheritance_and_override(nav, site, redirect_fragment):
    with site.lock:
        # ASCII header; the browser decodes the destination's UTF-8 id.
        site.redirects["/fragment-redirect"] = "/page/b" + redirect_fragment.replace("café", "caf%C3%A9")
    nav.evaluate("""() => {
        const link = document.createElement('a');
        link.id = 'fragment-redirect'; link.href = '/fragment-redirect#comments';
        link.textContent = 'redirect'; document.getElementById('paging-area').prepend(link);
    }""")
    nav.locator("#fragment-redirect").click()
    nav.wait_for_function("() => location.pathname === '/page/b' && window.__TOKEN === undefined")
    expected = {"": "#comments", "#café": "#caf%C3%A9", "#": ""}[redirect_fragment]
    assert nav.evaluate("() => location.hash") == expected
    assert nav.parsed == []
    assert site.seen("/fragment-redirect", enhanced=True) == 1


# ---- back to the entry of a native fragment link -------------------------------


def _follow_native_fragment(page, fragment: str) -> None:
    """Click a same-page fragment link ("Skip to content") like a visitor would."""
    link_id = "native-" + fragment
    if not page.locator("#" + link_id).count():
        _add_link(page, link_id, "#" + fragment)
    page.locator("#" + link_id).click()
    page.wait_for_function("fragment => location.hash === '#' + fragment", arg=fragment)
    # The browser creates this entry: it carries no castNav marker.
    assert page.evaluate("() => history.state") is None


@pytest.mark.parametrize("clicks", [1, 2])
def test_back_to_native_fragment_entry_shows_its_page(nav, site, clicks):
    for _ in range(clicks):
        _follow_native_fragment(nav, "comments")
    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    history_length = nav.evaluate("() => history.length")

    for _ in range(2):  # the entry stays usable for later visits
        nav.evaluate("() => history.back()")
        nav.wait_for_function("() => document.getElementById('marker').textContent === 'A PAGE'")
        assert nav.url == site.base + "/page/a#comments"
        assert nav.locator("#comments").evaluate("el => el === document.activeElement")
        nav.evaluate("() => history.forward()")
        nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
        assert _path(nav) == "/page/b"

    assert nav.evaluate("() => history.length") == history_length
    assert _same_document(nav) and _audio_untouched(nav)


def test_fragment_entry_stays_browser_native_after_leaving_and_returning(nav, site):
    _follow_native_fragment(nav, "comments")
    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'A PAGE'")
    assert nav.evaluate("() => history.state") is None

    # A draft on the page survives another jump link and Back.
    nav.evaluate("() => { document.getElementById('marker').dataset.kept = 'yes'; }")
    _follow_native_fragment(nav, "legacy")
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => location.hash === '#comments'")
    nav.wait_for_timeout(SETTLE_MS)
    assert nav.evaluate("() => document.getElementById('marker').dataset.kept") == "yes"
    assert _same_document(nav) and _audio_untouched(nav)


def test_native_fragment_entries_of_the_shown_page_stay_browser_native(nav, site):
    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    _follow_native_fragment(nav, "comments")
    _follow_native_fragment(nav, "legacy")
    nav.evaluate("() => { document.getElementById('marker').dataset.kept = 'yes'; }")

    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => location.hash === '#comments'")
    nav.evaluate("() => history.forward()")
    nav.wait_for_function("() => location.hash === '#legacy'")

    nav.wait_for_timeout(SETTLE_MS)
    # Nothing to load: the page (with anything typed into it) is still there.
    assert nav.evaluate("() => document.getElementById('marker').dataset.kept") == "yes"
    assert site.seen("/page/b", enhanced=True) == 1
    assert _same_document(nav) and _audio_untouched(nav)


def _paginate_with_htmx(nav, site, history_attribute: str) -> None:
    """Open page 2 of the list like a visitor: the shipped htmx bundle moves the address without us."""
    import cast

    def paginated(route):
        listing = '<p id="marker">A LIST 2</p><a id="to-b" href="/page/b">b</a><h2 id="comments">Comments</h2>'
        if route.request.headers.get(NAV_HEADER.lower()) == "1":
            listing = (
                '<meta name="cast-navigation-assets" content="fixture-v1">'
                f'<div id="paging-area"><h1>List</h1>{listing}</div>'
            )
        route.fulfill(content_type="text/html", body=listing)

    nav.route("**/page/a?page=2", paginated)
    bundle = Path(cast.__file__).parent / "static" / "cast" / "js" / "htmx.min.js"
    nav.add_script_tag(content=bundle.read_text(encoding="utf-8"))
    nav.wait_for_function("() => !!window.htmx")
    nav.evaluate(
        """historyAttribute => {
        const link = document.getElementById('relative-page-2');
        link.setAttribute('hx-get', '?page=2');
        link.setAttribute('hx-target', '#paging-area');
        link.setAttribute(historyAttribute, 'true');
        window.htmx.process(link);
        window.__navFetches = 0;
        const realFetch = window.fetch;
        window.fetch = (...args) => { window.__navFetches += 1; return realFetch(...args); };
    }""",
        history_attribute,
    )
    nav.locator("#relative-page-2").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'A LIST 2'")
    assert nav.url == site.base + "/page/a?page=2"


@pytest.mark.parametrize("history_attribute", ["hx-replace-url", "hx-push-url"])
def test_back_to_htmx_paginated_list_shows_it_and_keeps_audio(nav, site, history_attribute):
    _paginate_with_htmx(nav, site, history_attribute)
    history_length = nav.evaluate("() => history.length")

    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    assert nav.evaluate("() => history.length") == history_length + 1

    for _ in range(2):  # the entry stays usable for later visits
        nav.evaluate("() => history.back()")
        nav.wait_for_function("() => document.getElementById('marker').textContent === 'A LIST 2'")
        assert nav.url == site.base + "/page/a?page=2"
        assert _same_document(nav) and _audio_untouched(nav)
        nav.evaluate("() => history.forward()")
        nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
        assert _path(nav) == "/page/b"
        assert _same_document(nav) and _audio_untouched(nav)


@pytest.mark.parametrize("history_attribute", ["hx-replace-url", "hx-push-url"])
def test_native_fragment_after_htmx_pagination(nav, site, history_attribute):
    _paginate_with_htmx(nav, site, history_attribute)

    # The shown page is the paginated one: its fragment link loads nothing.
    _follow_native_fragment(nav, "comments")
    nav.wait_for_timeout(SETTLE_MS)
    assert nav.evaluate("() => window.__navFetches") == 0

    nav.locator("#to-b").click()
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'B PAGE'")
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => document.getElementById('marker').textContent === 'A LIST 2'")
    assert nav.url == site.base + "/page/a?page=2#comments"
    assert nav.evaluate("() => window.__navFetches") == 2
    assert _same_document(nav) and _audio_untouched(nav)


# ---- other navigation owners -------------------------------------------------


@pytest.mark.parametrize("owner", ["popstate", "htmx:beforeRequest", "htmx:beforeSwap", "htmx:historyRestore"])
@pytest.mark.parametrize("abort_supported", [True, False])
def test_external_navigation_invalidates_late_response_and_deadline(nav, site, owner, abort_supported):
    nav.evaluate(
        """abortSupported => {
        if (!abortSupported) window.AbortController = undefined;
        const realFetch = window.fetch;
        window.fetch = async (input, init) => {
            const response = await realFetch(input, init);
            const text = await response.text();
            return new Promise(resolve => {
                // Keep a usable response even if abort cannot stop delivery.
                window.__releaseNavigation = () => resolve({
                    url: response.url, redirected: response.redirected, ok: response.ok,
                    headers: response.headers, text: () => Promise.resolve(text)
                });
            });
        };
    }""",
        abort_supported,
    )
    nav.locator("#to-b").click()
    nav.wait_for_function("() => typeof window.__releaseNavigation === 'function'")
    nav.evaluate(
        """owner => {
        const target = document.getElementById('paging-area');
        if (owner === 'popstate') {
            history.replaceState({htmx: true}, '', '/restored');
            dispatchEvent(new PopStateEvent('popstate', {state: history.state}));
        } else {
            document.body.dispatchEvent(new CustomEvent(owner, {bubbles: true, detail: {target, elt: target}}));
            history.replaceState({htmx: true}, '', '/restored');
        }
        target.querySelector('#marker').textContent = 'RESTORED PAGE';
        window.__releaseNavigation();
    }""",
        owner,
    )
    nav.wait_for_timeout(SETTLE_MS)
    assert _marker(nav) == "RESTORED PAGE"
    assert _path(nav) == "/restored"
    assert _same_document(nav) and _audio_untouched(nav)
    assert nav.parsed == []
    if abort_supported:
        assert nav.evaluate("() => window.__aborted") == [site.base + "/page/b"]
    assert site.seen("/page/b", enhanced=False) == 0


def test_unrelated_htmx_target_does_not_cancel_navigation(nav, site):
    nav.evaluate("""() => {
        const target = document.createElement('aside');
        document.body.append(target);
        const fetch = window.fetch;
        window.fetch = async (input, init) => {
            document.body.dispatchEvent(new CustomEvent('htmx:beforeRequest', {detail: {target}}));
            return fetch(input, init);
        };
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    assert _marker(nav) == "B PAGE"
    assert _same_document(nav) and _audio_untouched(nav)


@pytest.mark.parametrize("destination", ["/page/new#caf%C3%A9", "/accounts/login/#comments"])
def test_popstate_fragment_redirect_forces_document_load(nav, site, destination):
    nav.locator("#to-fragment").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    nav.locator("#to-c").click()
    nav.wait_for_function("() => location.pathname === '/page/c'")
    with site.lock:
        site.redirects["/page/b"] = destination
    nav.evaluate("() => history.back()")
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")
    assert nav.url == site.base + destination
    assert site.seen("/page/b", enhanced=False) == 1


def test_htmx_non_swap_does_not_cancel_navigation(nav, site):
    nav.evaluate("""() => {
        const target = document.getElementById('paging-area');
        const fetch = window.fetch;
        window.fetch = async (input, init) => {
            document.body.dispatchEvent(new CustomEvent('htmx:beforeSwap', {detail: {target, shouldSwap: false}}));
            return fetch(input, init);
        };
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("() => location.pathname === '/page/b'")
    assert _marker(nav) == "B PAGE"
    assert _same_document(nav) and _audio_untouched(nav)


def test_push_fallback_to_same_path_drops_old_fragment(nav, site):
    nav.evaluate("""() => {
        history.replaceState(history.state, '', '/page/a#comments');
        const link = document.createElement('a');
        link.id = 'no-fragment'; link.href = '/page/a'; link.textContent = 'top';
        document.getElementById('paging-area').prepend(link);
    }""")

    def fail_enhanced(route):
        if route.request.headers.get(NAV_HEADER.lower()) == "1":
            route.fulfill(status=200, content_type="text/plain", body="synthetic non-HTML response")
        else:
            route.continue_()

    nav.route("**/page/a", fail_enhanced)
    nav.locator("#no-fragment").click()
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")
    assert nav.url == site.base + "/page/a"
    assert nav.evaluate("() => location.hash") == ""


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_dock_close_after_navigation_focuses_current_content(nav, site, motion):
    from playwright.sync_api import expect

    nav.emulate_media(reduced_motion="reduce")
    nav.evaluate("""() => {
        customElements.define('cast-audio-player', class extends HTMLElement {
            connectedCallback() { this.controller = {play() {}}; }
        });
        const content = document.getElementById('paging-area');
        const payload = document.createElement('script');
        payload.type = 'application/json'; payload.id = 'episode';
        payload.textContent = JSON.stringify({audioId: 1, title: 'Synthetic episode'});
        content.appendChild(payload);
        const button = document.createElement('button');
        button.id = 'episode-play'; button.setAttribute('data-cast-play', 'episode');
        button.textContent = 'Play episode'; content.appendChild(button);
        document.body.dispatchEvent(new Event('htmx:afterSettle'));
    }""")
    nav.locator("#episode-play").click()
    nav.locator("#to-b").click()
    expect(nav.locator("#marker")).to_have_text("B PAGE")
    assert _same_document(nav)
    nav.emulate_media(reduced_motion=motion)
    close = nav.locator(".cast-dock__close")
    close.focus()
    close.press("Enter")
    expect(nav.locator("#cast-persistent-player")).to_be_hidden()
    expect(nav.locator("#paging-area h1")).to_be_focused()


@pytest.mark.parametrize("ending", ["valid", "bad-continuation", "truncated"])
def test_streamed_html_requires_valid_utf8(nav, site, ending):
    nav.evaluate(
        """ending => {
        const original = document.getElementById('paging-area');
        const prefix = '<meta name="cast-navigation-assets" content="fixture-v1">'
            + '<div id="paging-area"><h1 id="marker">Gr';
        const chunks = [new TextEncoder().encode(prefix), Uint8Array.of(0xc3)];
        if (ending !== 'truncated') {
            chunks.push(Uint8Array.of(ending === 'valid' ? 0xbc : 0x28));
            chunks.push(new TextEncoder().encode('ße</h1></div>'));
        }
        const body = new ReadableStream({
            pull(controller) {
                if (chunks.length) controller.enqueue(chunks.shift());
                else controller.close();
            }
        });
        window.fetch = () => Promise.resolve(new Response(body, {
            headers: {'content-type': 'text/html'}
        }));
        window.addEventListener('pagehide', () => {
            sessionStorage.setItem('oldAreaIntact', String(original.isConnected &&
                original.querySelector('#marker').textContent === 'A PAGE'));
            sessionStorage.setItem('readerReleased', String(!body.locked));
        });
    }""",
        ending,
    )
    nav.locator("#to-b").click()
    if ending == "valid":
        nav.wait_for_function("() => document.getElementById('marker').textContent === 'Grüße'")
        assert _same_document(nav) and _audio_untouched(nav)
        assert site.seen("/page/b", enhanced=False) == 0
    else:
        nav.wait_for_function(
            "() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug",
            timeout=NAV_TIMEOUT_MS + 2000,
        )
        assert nav.parsed == []
        assert _marker(nav) == "B PAGE"
        assert nav.evaluate("sessionStorage.getItem('oldAreaIntact')") == "true"
        assert nav.evaluate("sessionStorage.getItem('readerReleased')") == "true"
        assert site.seen("/page/b", enhanced=False) == 1


@pytest.mark.parametrize("declared", [None, "1", "3145728"])
def test_oversized_html_is_cancelled_before_parsing(nav, site, declared):
    cancelled = []
    nav.expose_function("recordCancel", lambda: cancelled.append(True))
    nav.evaluate(
        """declared => {
        const realFetch = window.fetch;
        window.fetch = (url, opts) => {
            if (!String(url).endsWith('/page/b')) return realFetch(url, opts);
            const headers = {'content-type': 'text/html'};
            if (declared !== null) headers['content-length'] = declared;
            let chunks = 0;
            const body = new ReadableStream({
                pull(controller) {
                    if (chunks++ === 4) controller.close();
                    else controller.enqueue(new Uint8Array(1024 * 1024).fill(32));
                },
                cancel() { window.recordCancel(); }
            });
            return Promise.resolve(new Response(body, {headers}));
        };
    }""",
        declared,
    )
    nav.locator("#to-b").click()
    nav.wait_for_function("() => window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")
    assert nav.parsed == []
    assert cancelled == [True]
    assert site.seen("/page/b", enhanced=False) == 1


@pytest.mark.parametrize("href", ["#comments", "/page/a#comments"])
def test_native_fragment_retires_pending_page_without_late_swap(nav, site, href):
    nav.evaluate("""() => {
        const realFetch = window.fetch;
        window.fetch = (url, opts) => {
            if (!String(url).endsWith('/page/b')) return realFetch(url, opts);
            // Deliberately ignore abort: the generation fence must also hold.
            return new Promise(resolve => { window.releasePage = () => resolve(new Response(
                '<title>B</title><div id="paging-area"><p id="marker">B PAGE</p></div>',
                {headers: {'content-type': 'text/html'}})); });
        };
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("!!window.releasePage")
    nav.locator("#to-c").evaluate("(a, href) => a.href = href", href)
    nav.locator("#to-c").click()
    nav.wait_for_function("location.hash === '#comments'")
    native_focus = nav.evaluate("document.activeElement.id")
    nav.evaluate("window.releasePage()")
    nav.wait_for_timeout(SETTLE_MS)
    assert _marker(nav) == "A PAGE"
    assert _same_document(nav) and _audio_untouched(nav)
    assert nav.parsed == []
    assert site.seen("/page/b", enhanced=False) == 0
    assert nav.evaluate("document.activeElement.id") == native_focus


def test_destination_base_precedes_connection_and_media_requests(nav, site):
    requests = []
    nav.on("request", lambda request: requests.append(request.url))
    nav.route("**/page/deep/image.png", lambda route: route.fulfill(status=204))
    nav.route("**/page/deep/audio.mp3", lambda route: route.fulfill(status=204))
    nav.route(
        "**/page/deep/destination",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<meta name="cast-navigation-assets" content="fixture-v1"><div id="paging-area"><h1>Destination</h1>
                <base-capture></base-capture><img src="image.png" srcset="image.png 1x">
                <audio src="audio.mp3" preload="auto"></audio></div>""",
        ),
    )
    nav.evaluate("""() => {
        customElements.define('base-capture', class extends HTMLElement {
            connectedCallback() { window.connectedBase = this.baseURI; }
        });
        document.querySelector('#to-b').href = '/page/deep/destination';
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("!!window.connectedBase")
    assert nav.evaluate("window.connectedBase") == site.base + "/page/deep/destination"
    nav.wait_for_function("document.querySelector('img').complete")
    assert site.base + "/page/deep/image.png" in requests
    assert site.base + "/page/image.png" not in requests
    assert nav.locator("audio[src]").last.evaluate("el => el.src") == site.base + "/page/deep/audio.mp3"
    assert _audio_untouched(nav)


def test_navigation_uses_htmx_removal_before_processing_replacement(nav, site):
    nav.evaluate("""() => {
        window.lifecycle = [];
        window.htmx = {
            remove(node) {
                window.lifecycle.push(['cleanup', node.querySelector('#marker').textContent]);
                node.remove();
            },
            process(node) { window.lifecycle.push(['process', node.querySelector('#marker').textContent]); }
        };
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("location.pathname === '/page/b'")
    assert nav.evaluate("window.lifecycle") == [["cleanup", "A PAGE"], ["process", "B PAGE"]]
    assert _audio_untouched(nav)


def test_navigation_runs_real_htmx_cleanup_on_retired_content(nav, site):
    # The shipped htmx bundle, not a mock: its public remove() only detaches.
    import cast

    bundle = Path(cast.__file__).parent / "static" / "cast" / "js" / "htmx.min.js"
    nav.add_script_tag(content=bundle.read_text(encoding="utf-8"))
    nav.wait_for_function("() => !!window.htmx && typeof window.htmx.swap === 'function'")
    nav.evaluate("""() => {
        window.cleaned = [];
        document.addEventListener('htmx:beforeCleanupElement', event => {
            if (event.target.id === 'paging-area') {
                window.cleaned.push([event.target.querySelector('#marker').textContent, event.target.isConnected]);
            }
        });
    }""")
    nav.locator("#to-b").click()
    nav.wait_for_function("location.pathname === '/page/b'")
    assert nav.evaluate("window.cleaned") == [["A PAGE", True]]
    assert nav.evaluate("document.querySelector('#paging-area #marker').textContent") == "B PAGE"
    assert _audio_untouched(nav)


@pytest.mark.parametrize("marker", [None, "different-module-css-v2"])
def test_incompatible_asset_set_uses_native_load(nav, site, marker):
    nav.evaluate(
        """marker => {
        const meta = document.createElement('meta');
        meta.name = 'cast-navigation-assets'; meta.content = 'fixture-v1'; document.head.append(meta);
        const fetch = window.fetch;
        window.fetch = async (url, options) => {
            const response = await fetch(url, options);
            const html = await response.text();
            const tag = marker === null ? '' : `<meta name="cast-navigation-assets" content="${marker}">`;
            return new Response(html.replace(/<meta name="cast-navigation-assets"[^>]*>/g, '') + tag,
                {headers: {'content-type': 'text/html'}});
        };
    }""",
        marker,
    )
    nav.locator("#to-b").click()
    nav.wait_for_function("window.__TOKEN === undefined && !!window.__castPersistentAudioDebug")
    assert site.seen("/page/b", enhanced=False) == 1

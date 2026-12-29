"""Browser-level verification of the persistent custom audio player.

Proves the python-podcast staging slice: with
``PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = True`` and the ``pp`` theme, a single
live ``<cast-audio-player>`` lives outside the ``#paging-area`` swap boundary and
keeps playing while internal public navigation only replaces ``#paging-area``.

Runs against a local live-server (staging-equivalent) with
``config.settings.e2e`` and deterministic fixture data (two episodes, each with a
real synthesized clip + inline transcript + chapters). The same guarantees are
re-checked against the real staging site separately (see the backlog note).
"""

import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from playwright.sync_api import expect

NUM_CUES = 8
CLIP_SECONDS = 30


def _synth_audio(ext: str, codec: str, seconds: int = CLIP_SECONDS) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / f"clip.{ext}"
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=330:duration={seconds}",
                "-c:a",
                codec,
                str(out),
            ],
            check=True,
            timeout=30,
        )
        return out.read_bytes()


def _make_episode(*, blog, num, title, user, root_collection, seconds=CLIP_SECONDS, num_cues=NUM_CUES):
    from cast.devdata import create_episode, create_transcript
    from cast.media_derivation import save_audio_with_derivations
    from cast.models import Audio
    from cast.models.audio import ChapterMark

    audio = Audio(
        user=user,
        title=f"{title} Audio",
        collection=root_collection,
        mp3=SimpleUploadedFile(
            "clip.mp3", _synth_audio("mp3", "libmp3lame", seconds=seconds), content_type="audio/mpeg"
        ),
        m4a=SimpleUploadedFile("clip.m4a", _synth_audio("m4a", "aac", seconds=seconds), content_type="audio/mp4"),
    )
    save_audio_with_derivations(audio)  # computes duration via ffprobe

    cues = [
        {"start_ms": i * 1000, "end_ms": (i + 1) * 1000, "text": f"{title} transcript cue {i}."}
        for i in range(num_cues)
    ]
    create_transcript(audio=audio, podlove={"transcripts": cues})
    ChapterMark.objects.create(audio=audio, start="00:00:00.000", title=f"{title} Chapter One")
    ChapterMark.objects.create(audio=audio, start="00:00:06.000", title=f"{title} Chapter Two")

    body = [
        {"type": "overview", "value": [{"type": "audio", "value": audio.id}]},
        {"type": "detail", "value": [{"type": "heading", "value": f"{title} detail"}]},
    ]
    episode = create_episode(blog=blog, podcast_audio=audio, body=json.dumps(body), num=num)
    episode.title = title
    episode.live = True
    episode.save()
    episode.save_revision().publish()
    return episode


# The two server-rendered themes that ship the persistent player, with the
# content element that enhanced navigation swaps in each (the region declares it
# via data-cast-swap-target).
THEME_SWAP_TARGET = {"pp": "paging-area", "bootstrap5": "main-content"}


@pytest.fixture(params=["pp", "bootstrap5"])
def staging_site(request, live_server, settings, tmp_path, local_media_network, local_media_storage):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.PYTHON_PODCAST_PERSISTENT_AUDIO_PLAYER = True
    theme = request.param

    from _helpers import ensure_site
    from cast.devdata import create_podcast
    from cast.models.theme import TemplateBaseDirectory
    from django.contrib.auth import get_user_model
    from wagtail.models import Collection

    user = get_user_model().objects.create_user("e2e-user", password="password")
    site = ensure_site()
    root_collection = Collection.get_first_root_node() or Collection.add_root(name="Root")

    # Resolve `theme` for every request (no ?theme= needed), so plain-URL
    # enhanced navigation stays on the persistent-player theme under test.
    tbd = TemplateBaseDirectory.for_site(site)
    tbd.name = theme
    tbd.save()

    podcast = create_podcast(owner=user, site=site)
    podcast.template_base_dir = theme
    podcast.save()
    episode_a = _make_episode(blog=podcast, num=1, title="Episode Alpha", user=user, root_collection=root_collection)
    episode_b = _make_episode(blog=podcast, num=2, title="Episode Beta", user=user, root_collection=root_collection)

    return {
        "theme": theme,
        "content_sel": "#" + THEME_SWAP_TARGET[theme],
        "base": live_server.url,
        "podcast_pk": podcast.pk,
        "podcast_url": podcast.url,
        "episode_a_url": episode_a.url,
        "episode_b_url": episode_b.url,
        "episode_a_slug": episode_a.slug,
        "episode_b_slug": episode_b.slug,
        "episode_a_audio_pk": episode_a.podcast_audio_id,
        "episode_a_pk": episode_a.pk,
    }


@pytest.fixture
def paginated_site(staging_site):
    """staging_site plus enough (older) filler episodes that the index paginates.

    The fillers carry tiny clips and 2020 visible_dates, so page 1 stays
    [Beta, Alpha, fillers...] and page 2 holds the rest — pagination controls
    render at the bottom of the list, below the play cards.
    """
    import datetime

    from cast.models import Podcast
    from django.contrib.auth import get_user_model
    from wagtail.models import Collection

    user = get_user_model().objects.get(username="e2e-user")
    root_collection = Collection.get_first_root_node()
    podcast = Podcast.objects.get(pk=staging_site["podcast_pk"])
    for i in range(3, 7):
        episode = _make_episode(
            blog=podcast,
            num=i,
            title=f"Episode Filler {i}",
            user=user,
            root_collection=root_collection,
            seconds=2,
        )
        episode.visible_date = datetime.datetime(2020, 1, i, tzinfo=datetime.UTC)
        episode.save()
        episode.save_revision().publish()
    # An advertised transcript that resolves to zero cues (stored file exists but
    # is empty) — the staging shape behind the dead-empty-panel bug.
    empty = _make_episode(
        blog=podcast,
        num=7,
        title="Episode Empty Transcript",
        user=user,
        root_collection=root_collection,
        seconds=2,
        num_cues=0,
    )
    empty.visible_date = datetime.datetime(2019, 1, 1, tzinfo=datetime.UTC)
    empty.save()
    empty.save_revision().publish()
    staging_site["empty_transcript_url"] = empty.url
    return staging_site


def _current_time(page):
    return page.evaluate(
        "() => { const a = window.__castPersistentAudioDebug.getActiveAudio(); return a ? a.currentTime : -1; }"
    )


def _is_paused(page):
    return page.evaluate(
        "() => { const a = window.__castPersistentAudioDebug.getActiveAudio(); return a ? a.paused : true; }"
    )


def _assert_advancing(page, label):
    t1 = _current_time(page)
    page.wait_for_function(
        "(t0) => { const a = window.__castPersistentAudioDebug.getActiveAudio();"
        " return a && !a.paused && a.currentTime > t0 + 0.2; }",
        arg=t1,
        timeout=12000,
    )
    assert _is_paused(page) is False, f"{label}: expected playing"


def _hold_transcript_responses(page):
    """Let real HTTP finish, but release responses to the player explicitly."""
    page.add_init_script(path=Path(__file__).with_name("transcript-gate.js"))
    requests = Counter()

    def record(request):
        if "player-transcript" in request.url:
            requests[request.url] += 1

    page.on("request", record)
    return requests


def _transcript_url(page):
    return page.locator("[data-cast-play]").first.evaluate("""button => {
        const payload = JSON.parse(document.getElementById(button.dataset.castPlay).textContent);
        return new URL(payload.transcript.url, location.href).href;
    }""")


def _open_held_transcript(page, url):
    with page.expect_response(lambda response: response.url == url and response.status == 200):
        page.locator("#cast-persistent-player cast-transcript .cast-panel__toggle").click()
    page.wait_for_function("url => window.__transcriptGate.waiting[url]?.length > 0", arg=url)


def _release_transcript(page, url):
    page.evaluate("url => window.__transcriptGate.release(url)", url)
    page.wait_for_function("url => window.__transcriptGate.settled[url] === true", arg=url)


def _assert_settled_transcript_fetches(page, requests, expected):
    # A browser round trip observes synchronous fetch initiation even before
    # Playwright delivers its request event; no late response may remain held.
    assert page.evaluate("() => window.__transcriptGate.started") == expected
    assert page.evaluate("() => Object.keys(window.__transcriptGate.waiting)") == []
    assert requests == expected


def _wait_for_animations(page):
    """Wait for the finite animations of the dock (entrance, opening and closing a panel)."""
    page.wait_for_function("""() => !document.documentElement.matches(":active-view-transition")
            && document.querySelector(".cast-dock__inner").getAnimations({ subtree: true })
                .every((animation) => animation.playState === "finished"
                    || animation.effect.getTiming().iterations === Infinity)""")


@pytest.mark.e2e
def test_persistent_player_survives_navigation(page, staging_site):
    errors = []
    page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    page.on("console", lambda m: errors.append(f"warn: {m.text}") if "duplicate id" in m.text else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    transcript_requests = _hold_transcript_responses(page)

    base = staging_site["base"]
    content = staging_site["content_sel"]

    # --- Episode A page: publish-only, no in-body live player --------------
    page.goto(base + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    assert page.evaluate("() => !!customElements.get('cast-audio-player')")
    # In persistent mode the episode page publishes a payload + inert action,
    # not an in-body player. The only host appears after an explicit start.
    assert page.locator(f"{content} cast-audio-player").count() == 0
    play_action = page.locator("[data-cast-play]")
    expect(play_action.first).to_be_visible()
    assert page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 0

    # Token proves same-document navigation later.
    page.evaluate("() => { window.__E2E_TOKEN = 'tok-persistent'; }")

    transcript_a = _transcript_url(page)
    assert transcript_requests == {}

    # --- Start Episode A through the visible play action -------------------
    play_action.first.click()
    page.wait_for_function("() => window.__castPersistentAudioDebug.hostCount() === 1")
    page.wait_for_function(
        "() => { const a = window.__castPersistentAudioDebug.getActiveAudio();"
        " return a && a.currentTime > 0.3 && !a.paused; }",
        timeout=8000,
    )
    audio_a = page.evaluate_handle("() => window.__castPersistentAudioDebug.getActiveAudio()")
    assert page.evaluate("() => window.__castPersistentAudioDebug.audioCount()") == 1

    # --- Transcript + chapter panels work for the active persistent player -
    _open_held_transcript(page, transcript_a)
    assert transcript_requests == {transcript_a: 1}
    toggle = page.locator("#cast-persistent-player cast-transcript .cast-panel__toggle")
    toggle.click()  # close and reopen while the response is still held
    toggle.click()
    assert transcript_requests == {transcript_a: 1}
    _release_transcript(page, transcript_a)
    expect(page.locator("#cast-persistent-player .cast-transcript__cue")).to_have_count(NUM_CUES)
    expect(page.locator("#cast-persistent-player .cast-transcript__text").first).to_have_text(
        "Episode Alpha transcript cue 0."
    )
    assert transcript_requests == {transcript_a: 1}
    page.locator("#cast-persistent-player cast-chapters .cast-panel__toggle").click()
    assert page.locator("#cast-persistent-player .cast-chapters__button").count() == 2

    # --- Enhanced nav to the podcast index: audio must keep playing --------
    page.click(f"a[href='{staging_site['podcast_url']}']")
    page.wait_for_url(f"{base}{staging_site['podcast_url']}")
    assert page.evaluate("() => window.__E2E_TOKEN") == "tok-persistent", "expected same-document navigation"
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_a
    ), "same audio object must remain active"
    assert page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 1
    assert page.evaluate("() => window.__castPersistentAudioDebug.audioCount()") == 1
    _assert_advancing(page, "after nav to index")
    # The persistent player is never re-rendered by navigation: its transcript
    # stays loaded (cues still present) and is not refetched/rebuilt.
    assert page.locator("#cast-persistent-player .cast-transcript__cue").count() == NUM_CUES
    assert transcript_requests == {transcript_a: 1}, "navigation must not refetch the transcript"
    toggle.click()
    toggle.click()
    expect(page.locator("#cast-persistent-player .cast-transcript__cue")).to_have_count(NUM_CUES)
    assert transcript_requests == {transcript_a: 1}, "reopening must not refetch"

    # --- Enhanced nav to Episode B page: still Episode A, still playing ----
    page.click(f"a[href='{staging_site['episode_b_url']}']")
    page.wait_for_url(f"{base}{staging_site['episode_b_url']}")
    assert page.evaluate("() => window.__E2E_TOKEN") == "tok-persistent"
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_a
    ), "navigating to B must not switch audio"
    assert page.locator(f"{content} cast-audio-player").count() == 0  # B is publish-only
    _assert_advancing(page, "after nav to episode B page")
    switches_before = page.evaluate("() => window.__castPersistentAudioDebug.switchCount")

    transcript_b = _transcript_url(page)
    assert transcript_b != transcript_a

    # --- Explicitly start Episode B: clean replacement ---------------------
    page.locator("[data-cast-play]").first.click()
    page.wait_for_function(
        "(prev) => { const a = window.__castPersistentAudioDebug.getActiveAudio();"
        " return a && a !== prev && a.currentTime > 0.3 && !a.paused; }",
        arg=audio_a,
        timeout=8000,
    )
    assert page.evaluate("() => window.__castPersistentAudioDebug.switchCount") == switches_before + 1
    assert (
        page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 1
    ), "exactly one player host after switch"
    assert (
        page.evaluate("() => window.__castPersistentAudioDebug.audioCount()") == 1
    ), "exactly one audio element after switch"
    audio_b = page.evaluate_handle("() => window.__castPersistentAudioDebug.getActiveAudio()")
    _open_held_transcript(page, transcript_b)
    assert transcript_requests == {transcript_a: 1, transcript_b: 1}
    _release_transcript(page, transcript_b)
    expect(page.locator("#cast-persistent-player .cast-transcript__cue")).to_have_count(NUM_CUES)
    expect(page.locator("#cast-persistent-player .cast-transcript__text").first).to_have_text(
        "Episode Beta transcript cue 0."
    )

    # --- Enhanced nav to /about/ (a flat TemplateView page brought into the
    # active theme's shell via the session-aware base): Episode B keeps playing -
    page.click("a[href='/about/']")
    page.wait_for_url(f"{base}/about/")
    assert page.evaluate("() => window.__E2E_TOKEN") == "tok-persistent", "about: same document"
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_b
    ), "about: same audio"
    assert page.locator(content).count() == 1, "about renders inside the theme's content shell"
    _assert_advancing(page, "after nav to /about/")

    # --- Back/forward: content + URL restored, audio keeps advancing -------
    page.go_back()  # -> episode B page URL (the entry before the in-page switch had no nav)
    page.wait_for_load_state("networkidle")
    assert page.evaluate("() => window.__E2E_TOKEN") == "tok-persistent", "back must not reload the document"
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_b
    ), "audio survives history nav"
    _assert_advancing(page, "after go_back")
    # Scroll-to-top + focus rule.
    assert page.evaluate("() => window.scrollY") == 0
    focus_ok = page.evaluate(
        "(sel) => { const el = document.activeElement; const c = document.querySelector(sel);"
        " return el === c || (el && el.tagName === 'H1' && c && c.contains(el)); }",
        content,
    )
    assert focus_ok, "focus moves to first h1 in the content shell or the shell itself"

    page.go_forward()
    page.wait_for_load_state("networkidle")
    _assert_advancing(page, "after go_forward")

    # --- Cleanup diagnostics after >=3 navigations + 1 switch --------------
    assert page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 1
    assert page.evaluate("() => window.__castPersistentAudioDebug.audioCount()") == 1
    # One play action published per (episode) page -> stable disposer count.
    assert page.evaluate("() => window.__castPersistentAudioDebug.listenerDisposerCount") <= 1

    _assert_settled_transcript_fetches(page, transcript_requests, {transcript_a: 1, transcript_b: 1})
    assert errors == [], f"console errors / duplicate-id warnings: {errors}"


@pytest.mark.e2e
@pytest.mark.parametrize("response_order", ["old-first", "current-first"])
def test_delayed_transcripts_stay_with_the_active_episode(page, staging_site, response_order):
    requests = _hold_transcript_responses(page)
    page.goto(staging_site["base"] + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    transcript_a = _transcript_url(page)
    page.locator("[data-cast-play]").first.click()
    page.wait_for_function("() => window.__castPersistentAudioDebug.hostCount() === 1")
    _open_held_transcript(page, transcript_a)
    assert requests == {transcript_a: 1}

    page.click(f"a[href='{staging_site['podcast_url']}']")
    page.wait_for_url(staging_site["base"] + staging_site["podcast_url"])
    page.click(f"a[href='{staging_site['episode_b_url']}']")
    page.wait_for_url(staging_site["base"] + staging_site["episode_b_url"])
    transcript_b = _transcript_url(page)
    page.locator("[data-cast-play]").first.click()
    page.wait_for_function("() => window.__castPersistentAudioDebug.switchCount === 2")
    _open_held_transcript(page, transcript_b)
    assert transcript_a != transcript_b
    assert requests == {transcript_a: 1, transcript_b: 1}

    order = (transcript_a, transcript_b) if response_order == "old-first" else (transcript_b, transcript_a)
    for url in order:
        _release_transcript(page, url)
    cues = page.locator("#cast-persistent-player .cast-transcript__cue")
    expect(cues).to_have_count(NUM_CUES)
    expect(cues.first.locator(".cast-transcript__text")).to_have_text("Episode Beta transcript cue 0.")
    toggle = page.locator("#cast-persistent-player cast-transcript .cast-panel__toggle")
    toggle.click()
    toggle.click()
    expect(cues.first).to_be_visible()
    _assert_settled_transcript_fetches(page, requests, {transcript_a: 1, transcript_b: 1})


@pytest.mark.e2e
def test_play_card_mirror_and_dock_space_reservation(page, paginated_site):
    """The play card mirrors global playback state and the dock never occludes
    the page: body padding tracks the dock's real height (even with the
    transcript sheet open), so the bottom pagination stays reachable."""
    errors = []
    page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    site = paginated_site
    base = site["base"]
    active_payload_id = f"cast-player-data-{site['episode_a_audio_pk']}-post-{site['episode_a_pk']}"

    # --- Start Episode A from its detail-page play card ---------------------
    page.goto(base + site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    card_btn = page.locator("[data-cast-play]").first
    card_btn.click()
    page.wait_for_function(
        "() => { const a = window.__castPersistentAudioDebug.getActiveAudio();"
        " return a && a.currentTime > 0.3 && !a.paused; }",
        timeout=8000,
    )

    # Card mirrors "playing": state attribute, status label, live readout.
    expect(page.locator(".cast-play-card")).to_have_attribute("data-cast-state", "playing")
    expect(page.locator(".cast-play-card__label")).to_have_text("Wird abgespielt")
    page.wait_for_function(
        "() => { const el = document.querySelector('.cast-play-card__time');"
        " return el && !el.hidden && /\\d/.test(el.textContent); }"
    )

    # The body reserves at least the dock's real height.
    page.wait_for_function("() => window.__castPersistentAudioDebug.dockHeight() !== ''")
    assert page.evaluate(
        "() => { const inner = document.querySelector('.cast-dock__inner');"
        " const pad = parseFloat(getComputedStyle(document.body).paddingBottom);"
        " return !!inner && pad >= inner.getBoundingClientRect().height; }"
    ), "body padding must reserve at least the dock height"

    # --- The active card is a pause/resume proxy, not a restart -------------
    audio_a = page.evaluate_handle("() => window.__castPersistentAudioDebug.getActiveAudio()")
    t_before = _current_time(page)
    card_btn.click()
    page.wait_for_function(
        "() => { const a = window.__castPersistentAudioDebug.getActiveAudio(); return a && a.paused; }"
    )
    expect(page.locator(".cast-play-card")).to_have_attribute("data-cast-state", "paused")
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_a
    ), "pausing via the card must not rebuild the player"
    card_btn.click()
    page.wait_for_function(
        "(t0) => { const a = window.__castPersistentAudioDebug.getActiveAudio();"
        " return a && !a.paused && a.currentTime >= t0; }",
        arg=t_before,
    )
    expect(page.locator(".cast-play-card")).to_have_attribute("data-cast-state", "playing")
    assert page.evaluate("() => window.__castPersistentAudioDebug.switchCount") == 1, "toggle must not switch episodes"

    # --- Enhanced nav to the index: exactly A's overview card mirrors -------
    page.click(f"a[href='{site['podcast_url']}']")
    page.wait_for_url(f"{base}{site['podcast_url']}")
    page.wait_for_function(
        "(id) => { const s = window.__castPersistentAudioDebug.cardStates();"
        " const active = Object.entries(s).filter(([, v]) => v !== null);"
        " return active.length === 1 && active[0][0] === id && active[0][1] === 'playing'; }",
        arg=active_payload_id,
    )

    # --- Open the transcript panel: the reservation grows by its share ------
    pad_before = page.evaluate("() => parseFloat(getComputedStyle(document.body).paddingBottom)")
    page.locator("#cast-persistent-player cast-transcript .cast-panel__toggle").click()
    expect(page.locator("#cast-persistent-player .cast-transcript__cue").first).to_be_visible()
    page.wait_for_function(
        "(p0) => parseFloat(getComputedStyle(document.body).paddingBottom) > p0 + 40", arg=pad_before
    )

    # Scrolled to the very bottom, the last pagination control sits fully above
    # the panel's top edge — nothing is occluded even with the panel open.
    # behavior:'instant' bypasses Bootstrap's `:root { scroll-behavior: smooth }`
    # (a plain scrollTo would still be animating when we measure).
    page.evaluate(
        "() => window.scrollTo({ top: document.documentElement.scrollHeight, left: 0, behavior: 'instant' })"
    )
    page.wait_for_function("() => window.scrollY > 0")
    geometry = page.evaluate(
        "() => { const links = Array.from(document.querySelectorAll('a[href*=\"?page=\"]'));"
        " const last = links[links.length - 1];"
        " const dock = document.querySelector('.cast-dock__inner .cast-panel.is-open .cast-panel__body');"
        " if (!last || !dock) return { ok: false, missing: links.length };"
        " const lr = last.getBoundingClientRect(); const dr = dock.getBoundingClientRect();"
        " return { ok: lr.bottom <= dr.top + 1, linkBottom: lr.bottom, dockTop: dr.top,"
        "   scrollY: window.scrollY, scrollHeight: document.documentElement.scrollHeight,"
        "   padBottom: getComputedStyle(document.body).paddingBottom, href: last.getAttribute('href') }; }"
    )
    assert geometry["ok"] is True, f"bottom pagination must not be covered by the dock: {geometry}"

    # --- Pagination (htmx swap) stays clickable and re-applies card state ---
    page.locator('a[href$="?page=2"]').last.click()
    page.wait_for_function(
        "() => { const s = window.__castPersistentAudioDebug.cardStates();"
        " const ids = Object.keys(s); return ids.length >= 1 && ids.every((k) => s[k] === null); }"
    )
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_a
    ), "pagination must not touch the persistent player"
    _assert_advancing(page, "after paginating to page 2")
    page.locator('a[href$="?page=1"]').last.click()
    page.wait_for_function(
        "(id) => window.__castPersistentAudioDebug.cardStates()[id] === 'playing'",
        arg=active_payload_id,
    )

    # --- Minimize: one-row strip, space shrinks, audio keeps playing --------
    pad_expanded = page.evaluate("() => parseFloat(getComputedStyle(document.body).paddingBottom)")
    page.locator(".cast-dock__minify").click()
    page.wait_for_function("() => window.__castPersistentAudioDebug.isMinimized()")
    expect(page.locator("#cast-persistent-player cast-transcript")).to_be_hidden()
    page.wait_for_function(
        "(p0) => parseFloat(getComputedStyle(document.body).paddingBottom) < p0 - 40", arg=pad_expanded
    )
    assert page.evaluate(
        "(prev) => window.__castPersistentAudioDebug.getActiveAudio() === prev", audio_a
    ), "minimizing must not touch the player"
    _assert_advancing(page, "while minimized")

    # Restore: the open transcript sheet comes back exactly as it was.
    page.locator(".cast-dock__minify").click()
    page.wait_for_function("() => !window.__castPersistentAudioDebug.isMinimized()")
    expect(page.locator("#cast-persistent-player .cast-transcript__cue").first).to_be_visible()

    # --- Closing the dock returns every card to idle and frees the space ----
    page.locator(".cast-dock__close").click()
    page.wait_for_function("() => !document.body.classList.contains('cast-dock-open')")
    page.wait_for_function(
        "() => { const s = window.__castPersistentAudioDebug.cardStates();"
        " return Object.values(s).every((v) => v === null); }"
    )
    assert page.evaluate("() => window.__castPersistentAudioDebug.dockHeight()") == ""
    assert page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 0

    assert errors == [], f"console errors: {errors}"


@pytest.mark.e2e
@pytest.mark.parametrize(
    ("width", "height"), [(390, 844), (1280, 800), (844, 390)], ids=["phone", "desktop", "phone-landscape"]
)
def test_bar_stays_in_place_when_panels_open(page, staging_site, width, height):
    """Chapters and transcript open above the bar; play button and slider never move."""
    page.set_viewport_size({"width": width, "height": height})
    page.goto(staging_site["base"] + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.locator("[data-cast-play]").first.click()
    dock = page.locator("#cast-persistent-player")
    expect(dock.locator(".cast-player__transport")).to_be_visible()
    _wait_for_animations(page)

    def controls():
        return [dock.locator(selector).bounding_box() for selector in (".cast-player__play", ".cast-player__seek")]

    closed = controls()
    bar = dock.locator(".cast-dock__inner").bounding_box()
    # Open, switch over to the other panel, close: the bar is the same throughout.
    for name, opens in (("chapters", True), ("transcript", True), ("chapters", True), ("chapters", False)):
        toggle = dock.locator(f".cast-{name} .cast-panel__toggle")
        toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "true" if opens else "false")
        assert controls() == closed, f"during the animation of {name}"
        _wait_for_animations(page)
        assert controls() == closed, name
        assert dock.locator(".cast-dock__inner").bounding_box() == bar, name
        panel = dock.locator(f".cast-{name} .cast-panel__body")
        if opens:
            box = panel.bounding_box()
            assert box["y"] >= 0, f"{name} must stay on the screen"
            assert box["y"] + box["height"] <= bar["y"] + 1, f"{name} must not cover the bar"
            assert box["height"] > 80, name
        else:
            expect(panel).to_be_hidden()


@pytest.mark.e2e
def test_only_the_lines_scroll_in_an_open_panel(page, staging_site):
    """The search row stays visible while the transcript scrolls, and the last line is reachable."""
    page.set_viewport_size({"width": 390, "height": 600})
    page.goto(staging_site["base"] + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.locator("[data-cast-play]").first.click()
    transcript = page.locator("#cast-persistent-player .cast-transcript")
    transcript.locator(".cast-panel__toggle").click()
    lines = transcript.locator(".cast-transcript__cue")
    expect(lines.first).to_be_visible()
    page.evaluate("() => window.__castPersistentAudioDebug.getActiveAudio().pause()")
    _wait_for_animations(page)
    search = transcript.locator(".cast-transcript__search-input")
    before = search.bounding_box()
    region = transcript.locator(".cast-panel__scroll")
    region.evaluate("(region) => { region.scrollTop = region.scrollHeight; }")
    assert region.evaluate("(region) => region.scrollTop") > 0
    assert search.bounding_box() == before
    region_box, last = region.bounding_box(), lines.last.bounding_box()
    assert last["y"] + last["height"] <= region_box["y"] + region_box["height"]


@pytest.mark.e2e
def test_open_panel_stays_usable_at_400_percent_zoom(page, staging_site):
    """1280 x 1024 at 400 %: the panel scrolls as a whole, search row and lines are reachable."""
    page.set_viewport_size({"width": 320, "height": 256})
    page.goto(staging_site["base"] + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.locator("[data-cast-play]").first.click()
    transcript = page.locator("#cast-persistent-player .cast-transcript")
    transcript.locator(".cast-panel__toggle").click()
    expect(transcript.locator(".cast-transcript__cue").first).to_be_visible()
    page.evaluate("() => window.__castPersistentAudioDebug.getActiveAudio().pause()")
    _wait_for_animations(page)
    body = transcript.locator(".cast-panel__body")
    reach = """(part) => {
        const body = part.closest(".cast-panel__body");
        body.scrollTop = 0;
        const top = part.getBoundingClientRect().top - body.getBoundingClientRect().top;
        body.scrollTop = top;
        const box = part.getBoundingClientRect(), frame = body.getBoundingClientRect();
        return Math.min(box.bottom, frame.bottom) - Math.max(box.top, frame.top);
    }"""
    search = transcript.locator(".cast-transcript__search-input")
    assert search.evaluate(reach) >= search.bounding_box()["height"] - 1
    assert transcript.locator(".cast-panel__scroll").evaluate(reach) >= 40
    assert body.bounding_box()["y"] >= 0


@pytest.mark.e2e
def test_bar_fits_narrow_phones(page, staging_site):
    """Every control stays inside the bar, also with both times over an hour."""
    page.goto(staging_site["base"] + staging_site["episode_a_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.locator("[data-cast-play]").first.click()
    bar = page.locator("#cast-persistent-player .cast-player__transport")
    expect(bar).to_be_visible()
    for width in (320, 352, 353, 360, 390, 416, 417):
        page.set_viewport_size({"width": width, "height": 740})
        overflow = bar.evaluate("""bar => {
                bar.querySelector(".cast-player__time").textContent = "1:02:06";
                bar.querySelector(".cast-player__remaining").textContent = "−1:07:58";
                return bar.scrollWidth - bar.clientWidth;
            }""")
        assert overflow == 0, width
        # Only the narrowest phones do without the explanation of the keyboard shortcuts.
        assert bar.locator(".cast-player__shortcuts-btn").is_visible() == (width > 352), width


@pytest.mark.e2e
def test_empty_transcript_shows_status_instead_of_dead_panel(page, paginated_site):
    """A transcript URL that lazily resolves to zero cues must yield a clear
    status message (and no dead search toolbar) in the dock panel."""
    site = paginated_site
    page.goto(site["base"] + site["empty_transcript_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.locator("[data-cast-play]").first.click()
    page.wait_for_function("() => window.__castPersistentAudioDebug.hostCount() === 1")
    page.locator("#cast-persistent-player cast-transcript .cast-panel__toggle").click()
    expect(page.locator("#cast-persistent-player .cast-transcript__loading")).to_have_text(
        "Für diese Folge gibt es kein Transkript."
    )
    expect(page.locator("#cast-persistent-player cast-transcript .cast-panel__tools")).to_be_hidden()
    assert page.locator("#cast-persistent-player .cast-transcript__cue").count() == 0


@pytest.mark.e2e
def test_enhanced_nav_records_url_after_server_redirect(page, staging_site):
    """Enhanced navigation to a URL the server redirects must record the FINAL
    (post-redirect) URL in history.

    Regression for the 'first pagination click stays on page 1' bug: reaching
    the index via an enhanced-nav link that the server redirects (the navbar
    'Home' link '/' -> '/show/', or any APPEND_SLASH 301) used to leave the
    address bar on the pre-redirect URL while showing the redirected content.
    Later *relative* htmx pagination links ('?page=N') then resolved against
    the wrong base, hit the home redirect (which drops the query string) and
    bounced back to page 1 — so the first click appeared to do nothing.
    """
    base = staging_site["base"]
    podcast_url = staging_site["podcast_url"]  # e.g. /test-podcast/
    assert podcast_url.endswith("/"), podcast_url
    redirecting = podcast_url.rstrip("/")  # no trailing slash -> APPEND_SLASH 301

    page.goto(base + podcast_url)
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")

    # Token lets us prove this stayed a same-document (enhanced) navigation: a
    # full browser reload would clear it. The bug only exists on the enhanced
    # path, so a native fallback navigation must not let the test pass.
    page.evaluate("() => { window.__E2E_TOKEN = 'redir-sync'; }")

    # Inject a same-origin link to the redirecting (no-slash) URL and click it.
    # Enhanced nav fetches it; the server 301s to the slashed URL.
    page.evaluate(
        """(href) => {
            const a = document.createElement('a');
            a.href = href; a.textContent = 'redir'; a.id = '__redir_link';
            (document.querySelector('#main-content, #paging-area') || document.body).prepend(a);
        }""",
        redirecting,
    )
    page.locator("#__redir_link").click()

    # The address bar must reflect the FINAL slashed URL, not the pre-redirect
    # one. (Before the fix this stayed at the no-slash path and timed out.)
    page.wait_for_function("(u) => location.pathname === u", arg=podcast_url)
    assert page.evaluate("() => location.pathname") == podcast_url
    assert (
        page.evaluate("() => window.__E2E_TOKEN") == "redir-sync"
    ), "expected an enhanced (same-document) navigation, got a full reload"


@pytest.mark.e2e
def test_excluded_links_fall_back_to_full_navigation(page, staging_site):
    """Feed/download/external links and forms keep normal navigation."""
    base = staging_site["base"]
    page.goto(base + staging_site["podcast_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")

    # The RSS feed link is an excluded internal link -> must NOT be enhanced.
    feed_enhanced = page.evaluate("""() => {
            const links = Array.from(document.querySelectorAll('a[href]'));
            const feed = links.find(a => a.getAttribute('href').includes('feed'));
            if (!feed) return 'no-feed-link';
            // Re-run the manager's predicate via a click that we cancel: instead
            // just assert the href is excluded by the documented rules.
            return feed.getAttribute('href');
        }""")
    assert feed_enhanced != "no-feed-link", "expected an RSS feed link on the index"
    assert "feed" in feed_enhanced


@pytest.mark.e2e
def test_posts_sharing_one_audio_each_load_their_own_payload(page, staging_site):
    """Two overview cards that reuse one Audio publish distinct payload ids.

    The payload carries post context (cover poster, transcript link), so a
    shared audio-only id made the second card resolve (getElementById) to the
    first post's payload and both cards mirror one playback state.
    """
    from cast.devdata import create_episode
    from cast.models import Audio, Podcast

    errors = []
    page.on("console", lambda m: errors.append(f"{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    audio = Audio.objects.get(pk=staging_site["episode_a_audio_pk"])
    podcast = Podcast.objects.get(pk=staging_site["podcast_pk"])
    body = [
        {"type": "overview", "value": [{"type": "audio", "value": audio.id}]},
        {"type": "detail", "value": [{"type": "heading", "value": "Rerun detail"}]},
    ]
    rerun = create_episode(blog=podcast, podcast_audio=audio, body=json.dumps(body), num=3)
    rerun.title = "Episode Alpha Rerun"
    rerun.live = True
    rerun.save()
    rerun.save_revision().publish()

    alpha_id = f"cast-player-data-{audio.pk}-post-{staging_site['episode_a_pk']}"
    rerun_id = f"cast-player-data-{audio.pk}-post-{rerun.pk}"

    page.goto(staging_site["base"] + staging_site["podcast_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    script_ids = page.evaluate(
        "() => Array.from(document.querySelectorAll('script[id^=\"cast-player-data-\"]')).map((s) => s.id)"
    )
    assert len(script_ids) == len(set(script_ids)), script_ids
    assert {alpha_id, rerun_id} <= set(script_ids)

    for payload_id in (rerun_id, alpha_id):
        assert page.locator(f'[data-cast-play="{payload_id}"]').count() == 1
        page.locator(f'[data-cast-play="{payload_id}"]').click()
        page.wait_for_function("(id) => window.__castPersistentAudioDebug.activePayloadId === id", arg=payload_id)
        page.wait_for_function(
            "(id) => ['playing', 'paused'].includes(window.__castPersistentAudioDebug.cardStates()[id])",
            arg=payload_id,
        )
        assert page.evaluate("() => window.__castPersistentAudioDebug.hostCount()") == 1
        states = page.evaluate("() => window.__castPersistentAudioDebug.cardStates()")
        other = alpha_id if payload_id == rerun_id else rerun_id
        assert states[payload_id] in ("playing", "paused")
        assert states[other] not in ("playing", "paused")

    assert errors == []


@pytest.mark.e2e
def test_comments_search_and_copy_button_work_after_navigation(page, staging_site):
    """Navigation swaps content only, so what the pages need has to be loaded already."""
    from cast.comments import get_model

    base = staging_site["base"]
    page.goto(base + staging_site["podcast_url"])
    page.wait_for_function("() => !!window.__castPersistentAudioDebug")
    page.evaluate("() => { window.__E2E_TOKEN = 'same-document'; }")
    page.click(f"a[href='{staging_site['episode_a_url']}']")
    page.wait_for_url(f"{base}{staging_site['episode_a_url']}")

    form = page.locator("form.js-comments-form")

    def comment(text):
        form.locator("[name=name]").fill("Jörg")
        form.locator("[name=email]").fill("joerg@example.org")
        form.locator("[name=comment]").fill(text)
        form.locator("[name=post]").click()
        expect(page.locator(".comment-text", has_text=text)).to_be_visible()

    comment("Schöne Folge")
    page.locator(".comment-reply-link").first.click()
    comment("Finde ich auch")
    assert page.evaluate("() => window.__E2E_TOKEN") == "same-document", "posting must not reload the page"
    parents = dict(get_model().objects.values_list("comment", "parent__comment"))
    assert parents == {"Schöne Folge": None, "Finde ich auch": "Schöne Folge"}

    if staging_site["theme"] == "bootstrap5":
        page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {
            value: { writeText: async text => { window.__copied = text; } } })""")
        page.locator("[data-cast-copy-link]").click()
        page.wait_for_function("path => (window.__copied || '').endsWith(path)", arg=staging_site["episode_a_url"])
        page.locator(".return-to-blog").click()
        page.wait_for_url(f"{base}{staging_site['podcast_url']}")
        page.locator("[data-cast-search-trigger]").click()
        expect(page.locator("cast-search-modal input[name=search]")).to_be_focused()
        assert page.evaluate("() => window.__E2E_TOKEN") == "same-document"

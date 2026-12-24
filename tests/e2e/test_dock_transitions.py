"""Isolated browser regressions for deferred dock updates; no database or Vite."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
STATIC_JS = Path(__file__).resolve().parents[2] / "python_podcast/static/js"


@pytest.fixture(params=["persistent-player.js", "persistent-player.min.js"])
def dock(page, request):
    page.emulate_media(reduced_motion="no-preference")
    page.set_content("""
        <div id="cast-persistent-player" hidden></div>
        <div id="paging-area">
          <div class="cast-play-card" data-cast-episode-payload="a">
            <img class="cast-play-card__poster"><button id="play-a" data-cast-play="a">A</button>
          </div>
          <div class="cast-play-card" data-cast-episode-payload="b">
            <img class="cast-play-card__poster"><button id="play-b" data-cast-play="b">B</button>
          </div>
        </div>
        <script type="application/json" id="a">{"audioId":1,"title":"A","poster":"a.png"}</script>
        <script type="application/json" id="b">{"audioId":2,"title":"B","poster":"b.png"}</script>
    """)
    page.evaluate("""() => {
        window.plays = [];
        customElements.define('cast-audio-player', class extends HTMLElement {
            connectedCallback() {
                const payload = JSON.parse(document.getElementById(this.dataset.payload).textContent);
                this.controller = {play: () => window.plays.push(payload.audioId)};
            }
        });
        window.transitions = [];
        document.startViewTransition = update => {
            let finish;
            const finished = new Promise(resolve => { finish = resolve; });
            window.transitions.push({update, finish});
            return {finished};
        };
    }""")
    page.add_script_tag(path=str(STATIC_JS / request.param))
    return page


def _complete(page, index):
    page.evaluate(
        """async index => {
        window.transitions[index].update();
        window.transitions[index].finish();
        await Promise.resolve();
    }""",
        index,
    )


def _assert_active(page, audio_id, plays):
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") == audio_id
    assert page.evaluate("window.plays") == plays
    assert page.locator("cast-audio-player").count() == 1


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_latest_activation_owns_update_and_cleanup(dock, order):
    dock.locator("#play-a").click()
    dock.locator("#play-b").click()
    assert dock.evaluate("window.transitions.length") == 2
    _complete(dock, order[0])
    if order[0] == 0:
        assert dock.locator("cast-audio-player").count() == 0
        assert dock.evaluate("window.plays") == []
        assert (
            dock.locator("#play-b").evaluate("button => button.closest('.cast-play-card').style.viewTransitionName")
            == "cast-vt-card"
        )
        assert dock.locator("#cast-persistent-player").evaluate(
            "region => region.classList.contains('cast-vt-active')"
        )
    _complete(dock, order[1])
    _assert_active(dock, 2, [2])
    assert not dock.locator("#cast-persistent-player").evaluate(
        "region => region.classList.contains('cast-vt-active')"
    )


@pytest.mark.parametrize("fallback", ["reduced-motion", "no-api"])
def test_non_transition_activation_supersedes_pending_update(dock, fallback):
    dock.locator("#play-a").click()
    if fallback == "reduced-motion":
        dock.emulate_media(reduced_motion="reduce")
    else:
        dock.evaluate("document.startViewTransition = undefined")
    dock.locator("#play-b").click()
    assert dock.evaluate("window.transitions.length") == 1
    _assert_active(dock, 2, [2])
    _complete(dock, 0)
    _assert_active(dock, 2, [2])
    assert not dock.locator("#cast-persistent-player").evaluate(
        "region => region.classList.contains('cast-vt-active')"
    )


@pytest.mark.parametrize("reduced_motion", ["reduce", "no-preference"])
def test_close_invalidates_pending_switch_and_allows_reactivation(dock, reduced_motion):
    dock.locator("#play-a").click()
    _complete(dock, 0)
    dock.locator("#play-b").click()
    dock.emulate_media(reduced_motion=reduced_motion)
    # Keep the close fallback from racing assertions on a slow runner. Animation
    # completion below is explicit; no real time needs to pass.
    dock.evaluate("""() => {
        const setTimeout = window.setTimeout.bind(window);
        window.closeTimeoutHits = 0;
        window.setTimeout = (callback, delay) => {
            if (delay === 400) {
                window.closeTimeoutHits += 1;
                return setTimeout(() => {}, 0);
            }
            return setTimeout(callback, delay);
        };
    }""")
    dock.locator(".cast-dock__close").click()
    assert dock.evaluate("window.closeTimeoutHits") == (1 if reduced_motion == "no-preference" else 0)
    _complete(dock, 1)
    if reduced_motion == "no-preference":
        # Drive the animation end explicitly instead of depending on a timer/CSS.
        dock.locator(".cast-dock__inner").evaluate(
            "el => el.dispatchEvent(new AnimationEvent('animationend', {animationName: 'cast-dock-sink'}))"
        )
    assert dock.locator("cast-audio-player").count() == 0
    assert dock.evaluate("window.__castPersistentAudioDebug.activeAudioId") is None
    assert dock.evaluate("window.plays") == [1]
    assert dock.locator("#cast-persistent-player").evaluate("region => region.hidden")
    dock.emulate_media(reduced_motion="reduce")
    dock.locator("#play-b").click()
    _assert_active(dock, 2, [1, 2])


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
@pytest.mark.parametrize("replacement", [False, True])
def test_keyboard_close_returns_focus_to_current_episode(dock, motion, replacement):
    from playwright.sync_api import expect

    dock.locator("#play-a").click()
    _complete(dock, 0)
    dock.emulate_media(reduced_motion=motion)
    if replacement:
        dock.locator("#play-a").evaluate(
            "button => button.outerHTML = '<button id=updated-play data-cast-play=a>A</button>'"
        )
    close = dock.locator(".cast-dock__close")
    close.focus()
    close.press("Enter")
    expect(dock.locator("#cast-persistent-player")).to_be_hidden()
    expect(dock.locator("#updated-play" if replacement else "#play-a")).to_be_focused()


def test_superseded_close_does_not_steal_focus(dock):
    dock.locator("#play-a").click()
    _complete(dock, 0)
    dock.evaluate("""() => {
        const realSetTimeout = window.setTimeout.bind(window);
        window.closeCompletion = null;
        window.setTimeout = (callback, delay) => {
            if (delay === 400) { window.closeCompletion = callback; return 1; }
            return realSetTimeout(callback, delay);
        };
    }""")
    dock.locator(".cast-dock__close").click()
    dock.locator("#play-b").click()
    _complete(dock, 1)
    dock.locator(".cast-dock__close").focus()
    dock.evaluate("window.closeCompletion()")
    _assert_active(dock, 2, [1, 2])
    from playwright.sync_api import expect

    expect(dock.locator(".cast-dock__close")).to_be_focused()


def test_close_keeps_focus_moved_outside_during_animation(dock):
    from playwright.sync_api import expect

    dock.locator("#play-a").click()
    _complete(dock, 0)
    dock.evaluate("""() => {
        document.querySelector('.cast-dock__close').click();
        document.querySelector('#play-b').focus();
        document.querySelector('.cast-dock__inner').dispatchEvent(
            new AnimationEvent('animationend', {animationName: 'cast-dock-sink'}));
    }""")
    expect(dock.locator("#cast-persistent-player")).to_be_hidden()
    expect(dock.locator("#play-b")).to_be_focused()


@pytest.mark.parametrize("fault", ["throw-before", "throw-after", "reject-before", "reject-after", "success"])
def test_transition_start_failure_activates_once_and_cleans_owned_state(dock, fault):
    errors = []
    dock.on("pageerror", lambda error: errors.append(str(error)))
    dock.evaluate(
        """fault => {
        window.injectedFault = false;
        document.startViewTransition = update => {
            window.injectedFault = true;
            window.delayedUpdate = update;
            if (fault === 'throw-before') throw new Error('synthetic startup failure');
            if (fault !== 'reject-before') update();
            if (fault === 'throw-after') throw new Error('synthetic failure after update');
            const failed = fault.startsWith('reject');
            return {
                ready: failed ? Promise.reject(new Error('synthetic ready rejection')) : Promise.resolve(),
                updateCallbackDone: failed ? Promise.reject(new Error('update rejection')) : Promise.resolve(),
                finished: failed ? Promise.reject(new Error('synthetic finished rejection')) : Promise.resolve()
            };
        };
    }""",
        fault,
    )
    dock.locator("#play-a").click()
    dock.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === 1")
    assert dock.evaluate("window.injectedFault")
    # A callback delivered after fallback must not activate twice.
    if fault == "reject-before":
        dock.evaluate("window.delayedUpdate()")
    _assert_active(dock, 1, [1])
    assert not dock.locator("#cast-persistent-player").evaluate("el => el.classList.contains('cast-vt-active')")
    assert dock.evaluate("""() => [...document.querySelectorAll('*')].every(el => !el.style.viewTransitionName)""")
    # Flush the browser's unhandled rejection reporting, not just microtasks.
    dock.evaluate("() => new Promise(resolve => setTimeout(resolve, 0))")
    assert errors == []


def test_rejected_old_transition_cannot_activate_or_clean_new_owner(dock):
    dock.evaluate("""() => {
        document.startViewTransition = update => {
            let reject;
            const finished = new Promise((_, fail) => { reject = fail; });
            window.transitions.push({update, reject});
            return {finished};
        };
    }""")
    dock.locator("#play-a").click()
    dock.locator("#play-b").click()
    dock.evaluate("window.transitions[0].reject(new Error('superseded'))")
    assert dock.locator("cast-audio-player").count() == 0
    assert dock.locator("#cast-persistent-player").evaluate("el => el.classList.contains('cast-vt-active')")
    dock.evaluate("window.transitions[1].update()")
    _assert_active(dock, 2, [2])


def _partial_dock_page(page, asset_name):
    page.set_content("""
        <div id="cast-persistent-player" hidden></div>
        <div id="paging-area">
          <div class="cast-play-card" data-cast-episode-payload="a">
            <button id="play-a" data-cast-play="a">A</button>
          </div>
          <div class="cast-play-card" data-cast-episode-payload="b">
            <button id="play-b" data-cast-play="b">B</button>
          </div>
        </div>
        <script type="application/json" id="a">{"audioId":1,"title":"A"}</script>
        <script type="application/json" id="b">{"audioId":2,"title":"B"}</script>
    """)
    page.evaluate("""() => {
        window.liveControllers = new Set();
        window.livePanels = new Set();
        window.panelListeners = 0;
        window.injectedError = new Error('original dock failure');
        window.failAt = null;
        window.registry = new Map();
        customElements.define('cast-audio-player', class extends HTMLElement {
            connectedCallback() {
                const audio = document.createElement('audio');
                let paused = true;
                Object.defineProperty(audio, 'paused', {get: () => paused});
                this.appendChild(audio);
                const controller = new EventTarget();
                controller.play = () => {
                    if (window.failAt === 'play') throw window.injectedError;
                    paused = false;
                    audio.dispatchEvent(new Event('play'));
                };
                this.controller = controller;
                window.registry.set(this.id, controller);
                window.liveControllers.add(controller);
                document.dispatchEvent(new CustomEvent('cast:player-ready', {detail: {playerId: this.id}}));
                if (window.failAt === 'player') throw window.injectedError;
            }
            disconnectedCallback() {
                window.liveControllers.delete(this.controller);
                window.registry.delete(this.id);
                this.controller = null;
                if (window.failAt === 'old-disconnect') throw new Error('old dock teardown failure');
            }
        });
        for (const name of ['transcript', 'chapters']) {
            customElements.define('cast-' + name, class extends HTMLElement {
                connectedCallback() {
                    this.controller = window.registry.get(this.getAttribute('for'));
                    this.listener = () => {};
                    this.controller.addEventListener('tick', this.listener);
                    window.panelListeners++;
                    window.livePanels.add(this);
                    if (window.failAt === name) throw window.injectedError;
                }
                disconnectedCallback() {
                    this.controller.removeEventListener('tick', this.listener);
                    window.panelListeners--;
                    window.livePanels.delete(this);
                }
            });
        }
        document.startViewTransition = update => {
            const done = Promise.resolve().then(update);
            return {ready: done, updateCallbackDone: done, finished: done};
        };
    }""")
    # Use the same source/minified parameterization as the existing fixture.
    page.add_script_tag(path=str(STATIC_JS / asset_name))


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
@pytest.mark.parametrize("fault", ["player", "transcript", "chapters", "play"])
def test_partial_custom_element_failure_clears_dock_and_next_play_recovers(page, asset_name, motion, fault):
    # Real custom-element connection callbacks report exceptions to window;
    # appendChild itself does not throw. Fail after allocating resources so
    # disconnect must clean a genuinely partially connected element.
    page.emulate_media(reduced_motion=motion)
    _partial_dock_page(page, asset_name)
    page.locator("#play-a").click()
    page.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === 1")
    page.evaluate("fault => { window.failAt = fault; }", fault)
    page.locator("#play-b").click()
    page.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === null")
    assert page.evaluate("window.__castPersistentAudioDebug.lastDockError === window.injectedError")
    assert page.locator("#cast-persistent-player").evaluate("el => el.hidden && !el.hasAttribute('data-cast-active')")
    assert page.locator("cast-audio-player, cast-transcript, cast-chapters, audio").count() == 0
    assert page.evaluate("[liveControllers.size, livePanels.size, panelListeners]") == [0, 0, 0]
    assert page.evaluate("window.__castPersistentAudioDebug.cardStates()") == {"a": None, "b": None}
    assert page.evaluate("window.__castPersistentAudioDebug.dockHeight()") == ""
    page.evaluate("window.failAt = null")
    # Retry the failed episode explicitly; no stale 'active' card may toggle it.
    page.locator("#play-b").click()
    page.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === 2")
    assert page.locator("cast-audio-player audio").count() == 1
    assert page.evaluate("[liveControllers.size, livePanels.size, panelListeners]") == [1, 2, 2]
    assert page.evaluate("window.__castPersistentAudioDebug.cardStates()") == {"a": None, "b": "playing"}


@pytest.fixture(params=["persistent-player.js", "persistent-player.min.js"])
def asset_name(request):
    return request.param


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_previous_dock_teardown_error_does_not_fail_the_new_dock(page, asset_name, motion):
    # An error from disconnecting the OLD player during an in-place switch is
    # not a failure of the new build; the new dock must stay connected.
    page.emulate_media(reduced_motion=motion)
    _partial_dock_page(page, asset_name)
    page.locator("#play-a").click()
    page.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === 1")
    page.evaluate("window.failAt = 'old-disconnect'")
    page.locator("#play-b").click()
    page.wait_for_function("window.__castPersistentAudioDebug.activeAudioId === 2")
    assert page.evaluate("window.__castPersistentAudioDebug.lastDockError") is None
    assert page.locator("cast-audio-player audio").count() == 1
    assert page.evaluate("[liveControllers.size, livePanels.size, panelListeners]") == [1, 2, 2]


def _deferred_player(page, asset_name):
    page.emulate_media(reduced_motion="reduce")
    page.set_content("""
        <div id="cast-persistent-player" hidden></div><div id="paging-area">
        <button id="play-a" data-cast-play="a">A</button>
        <button id="play-b" data-cast-play="b">B</button></div>
        <script type="application/json" id="a">{"audioId":1,"title":"A"}</script>
        <script type="application/json" id="b">{"audioId":2,"title":"B"}</script>
    """)
    page.evaluate("""() => {
        window.waiters = new Map(); window.allWaiters = []; window.readyListeners = new Set();
        window.plays = []; window.players = [];
        const set = window.setTimeout.bind(window), clear = window.clearTimeout.bind(window);
        window.setTimeout = (fn, ms) => {
            if (ms !== 15000) return set(fn, ms);
            const id = set(() => {}, 100000);
            window.waiters.set(id, fn); window.allWaiters.push(fn); return id;
        };
        window.clearTimeout = id => { window.waiters.delete(id); clear(id); };
        const add = document.addEventListener.bind(document), remove = document.removeEventListener.bind(document);
        document.addEventListener = (name, fn, opts) => {
            if (name === 'cast:player-ready') window.readyListeners.add(fn);
            add(name, fn, opts);
        };
        document.removeEventListener = (name, fn, opts) => {
            if (name === 'cast:player-ready') window.readyListeners.delete(fn);
            remove(name, fn, opts);
        };
        customElements.define('cast-audio-player', class extends HTMLElement {
            connectedCallback() { window.players.push(this); }
        });
        window.deliverReady = player => {
            player.append(document.createElement('audio'));
            player.controller = {play: () => window.plays.push(
                JSON.parse(document.getElementById(player.dataset.payload).textContent).title)};
            document.dispatchEvent(new CustomEvent('cast:player-ready', {detail: {playerId: player.id}}));
        };
    }""")
    page.add_script_tag(path=str(STATIC_JS / asset_name))


def test_readiness_expiry_clears_owner_and_retry_recovers(page, asset_name):
    from playwright.sync_api import expect

    _deferred_player(page, asset_name)
    page.locator("#play-a").click()
    assert page.evaluate("[waiters.size, readyListeners.size]") == [1, 1]
    page.evaluate("[...waiters.values()][0]()")
    expect(page.get_by_role("alert")).to_contain_text("konnte nicht gestartet werden")
    close = page.get_by_role("alert").get_by_role("button", name="Player schließen")
    assert close.inner_text() == ""  # an icon: the button is too narrow for a word
    assert page.evaluate("[waiters.size, readyListeners.size]") == [0, 0]
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") is None
    assert page.locator("cast-audio-player").count() == 0
    page.evaluate("document.getElementById('a').remove()")
    page.get_by_role("button", name="Erneut versuchen").click()
    page.evaluate("deliverReady(players[1])")
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") == 1
    assert page.evaluate("[waiters.size, readyListeners.size]") == [0, 0]
    assert len(page.evaluate("window.plays")) == 1
    expect(page.get_by_role("alert")).to_have_count(0)


def test_switch_close_and_late_readiness_do_not_steal_current_owner(page, asset_name):
    _deferred_player(page, asset_name)
    page.locator("#play-a").click()
    page.locator("#play-b").click()
    page.evaluate("deliverReady(players[0]); allWaiters[0]()")
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") == 2
    assert page.evaluate("[waiters.size, readyListeners.size]") == [1, 1]
    assert page.evaluate("window.plays") == []
    page.evaluate("deliverReady(players[1])")
    assert page.evaluate("[waiters.size, readyListeners.size]") == [0, 0]
    assert len(page.evaluate("window.plays")) == 1
    page.locator("#play-a").click()
    page.locator(".cast-dock__close").click()
    assert page.evaluate("[waiters.size, readyListeners.size]") == [0, 0]
    page.evaluate("deliverReady(players[2]); allWaiters[2]()")
    assert page.locator("cast-audio-player").count() == 0
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") is None


def test_current_audio_error_offers_retry_after_readiness(page, asset_name):
    from playwright.sync_api import expect

    _deferred_player(page, asset_name)
    page.locator("#play-a").click()
    page.evaluate("deliverReady(players[0])")
    page.locator("#play-b").click()
    page.evaluate("""() => {
        deliverReady(players[1]);
        players[0].querySelector('audio').dispatchEvent(new Event('error'));
        players[1].querySelector('audio').dispatchEvent(new Event('pause'));
    }""")
    expect(page.get_by_role("alert")).to_have_count(0)
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") == 2

    page.locator("cast-audio-player audio").dispatch_event("error")
    expect(page.get_by_role("alert")).to_contain_text("Das Audio konnte nicht geladen werden")
    expect(page.locator("cast-audio-player")).to_have_count(0)
    # Enhanced navigation may have removed the page's payload for the episode.
    page.evaluate("document.getElementById('b').remove()")
    page.get_by_role("button", name="Erneut versuchen").click()
    page.evaluate("deliverReady(players[2])")
    assert page.evaluate("window.__castPersistentAudioDebug.activeAudioId") == 2
    assert page.evaluate("window.plays") == ["A", "B", "B"]
    expect(page.get_by_role("alert")).to_have_count(0)

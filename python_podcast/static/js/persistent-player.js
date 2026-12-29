/*
 * Persistent audio player + enhanced navigation (python-podcast staging proof).
 *
 * Keeps a single live <cast-audio-player> (registered by django-cast's
 * custom-player bundle) alive OUTSIDE the #paging-area swap boundary, so audio
 * started on one page keeps playing while internal public navigation only
 * replaces #paging-area. Episode pages publish a sanitized payload (json_script)
 * plus an inert "play this episode" action; clicking it loads that episode into
 * the persistent player. Merely navigating to an episode never interrupts
 * playback — only an explicit play action switches the source.
 *
 * Dependency-free vanilla JS. It composes the same public HTML contract the
 * django-cast custom player already consumes (a json_script payload + a
 * <cast-audio-player data-payload>), so it needs no django-cast internals. htmx
 * is used only, optionally, to re-process swapped-in content (pagination).
 *
 * Enhanced navigation re-checks the final (post-redirect) URL, has a deadline
 * with a full-load fallback, and reconciles redirected back/forward entries;
 * see docs/enhanced_navigation.rst.
 *
 * Diagnostics for tests live on window.__castPersistentAudioDebug.
 */
(function () {
  "use strict";

  var REGION_ID = "cast-persistent-player";
  var PLAYER_ID = "cast-persistent-audio";
  var DATA_ID = "cast-persistent-data";
  // Id of the per-page content element swapped by enhanced navigation. Themes
  // declare it on the region via data-cast-swap-target (pp: "paging-area";
  // bootstrap5: "main-content"). Resolved in init().
  var PAGING_ID = "paging-area";

  // Path prefixes that must always use a full document load (never enhanced).
  var EXCLUDED_PREFIXES = [
    "/admin",
    "/django-admin",
    "/cms",
    "/accounts",
    "/account",
    "/auth",
    "/login",
    "/logout",
    "/media",
    "/static",
    "/api",
    "/comments",
  ];
  // Path suffixes (feed / download / media files) that must use a full load.
  var EXCLUDED_SUFFIXES = [".mp3", ".m4a", ".oga", ".opus", ".xml", ".rss", ".json", ".zip", ".pdf"];
  // Deadline for one enhanced navigation (request + body). Past it the browser
  // does a normal full load instead. Themes/tests may override it on the region
  // via data-cast-nav-timeout-ms. Resolved in init().
  var NAV_TIMEOUT_MS = 15000;
  var PLAYER_READY_TIMEOUT_MS = 15000;
  // Bound buffered bytes and DOMParser work, including decoded compressed bodies.
  var NAV_MAX_BYTES = 2 * 1024 * 1024;

  var CLOSE_ICON =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  // Chevron-down; CSS rotates it 180° while the dock is minimized.
  var MINIFY_ICON =
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>';

  var state = {
    activePayloadId: null,
    activeAudioId: null,
    activeOpener: null,
    switchCount: 0,
    pageDisposers: [],
    // Guards the async close animation against a re-activation racing it: each
    // close takes a sequence number; activating (or a newer close) bumps it so a
    // stale finish() no-ops instead of tearing down the freshly built dock.
    closeSeq: 0,
    closeCancel: null,
    // Same idea for the View Transition: a rapid second activate supersedes the
    // first. vtSeq generation-scopes updates and cleanup; close and non-VT
    // activation invalidate it too, so a stale transition can't rebuild or strip the
    // current dock's names/class; vtSourcePoster/vtSourceCard track the morph
    // sources so their names are cleared before the next snapshot (two elements
    // sharing a view-transition-name in one snapshot aborts the transition).
    vtSeq: 0,
    vtSourcePoster: null,
    vtSourceCard: null,
    // Listeners scoped to the lifetime of the current dock (audio events that
    // mirror playback state onto the page's play cards). Disposed on teardown.
    dockDisposers: [],
    dockSeq: 0,
    readinessCancel: null,
    dockResizeObserver: null,
    lastCardTimeText: "",
    lastDockError: null,
  };

  // Clear the morph view-transition-names currently held by the dock (poster +
  // inner) and the tracked source poster/card, so the next snapshot has unique
  // names even if a prior transition has not run its cleanup yet.
  function clearMorphNames() {
    if (state.vtSourcePoster) {
      state.vtSourcePoster.style.viewTransitionName = "";
      state.vtSourcePoster = null;
    }
    if (state.vtSourceCard) {
      state.vtSourceCard.style.viewTransitionName = "";
      state.vtSourceCard = null;
    }
    var region = getRegion();
    if (!region) {
      return;
    }
    var dockPoster = region.querySelector(".cast-dock__poster");
    if (dockPoster) {
      dockPoster.style.viewTransitionName = "";
    }
    var inner = region.querySelector(".cast-dock__inner");
    if (inner) {
      inner.style.viewTransitionName = "";
    }
  }

  // Cancel an in-flight close animation/teardown (called before (re)activating),
  // so a pending finish() can't dismiss the new dock and the closing animation
  // never leaks onto it.
  function cancelPendingClose() {
    state.closeSeq += 1;
    if (state.closeCancel) state.closeCancel();
    var region = getRegion();
    if (region) {
      region.removeAttribute("data-cast-closing");
    }
  }

  function prefersReducedMotion() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // The play card a "play this episode" button belongs to — the View Transition
  // morph source that grows into the dock.
  function cardFor(button) {
    if (!button || !button.closest) {
      return null;
    }
    return button.closest(".cast-play-card");
  }

  // The card's poster: a nested morph pair that glides into the dock poster.
  function cardPosterFor(button) {
    var card = cardFor(button);
    return card ? card.querySelector(".cast-play-card__poster") : null;
  }

  // ---- persistent player lifecycle -----------------------------------------

  function getRegion() {
    return document.getElementById(REGION_ID);
  }

  function getPersistentPlayerEl() {
    var region = getRegion();
    return region ? region.querySelector("cast-audio-player") : null;
  }

  function getActiveAudio() {
    var player = getPersistentPlayerEl();
    return player ? player.querySelector("audio") : null;
  }

  function parsePayload(payloadId) {
    var script = document.getElementById(payloadId);
    if (!script || !script.textContent) {
      return null;
    }
    try {
      return { raw: script.textContent, data: JSON.parse(script.textContent) };
    } catch (err) {
      return null;
    }
  }

  // ---- dock space reservation ----------------------------------------------
  // The dock is fixed to the bottom edge and its height depends on the width, the
  // titles and the minimized state, so a static body padding cannot keep the page
  // content reachable. --cast-dock-height tracks the bar's real height; the CSS
  // reserves padding-bottom/scroll-padding-bottom from it and adds the share of an
  // open transcript/chapters panel, which sits above the bar. The footer and the
  // pagination controls always scroll clear of the dock.

  function releaseDockSpace() {
    if (state.dockResizeObserver) {
      state.dockResizeObserver.disconnect();
      state.dockResizeObserver = null;
    }
    document.documentElement.style.removeProperty("--cast-dock-height");
  }

  function reserveDockSpace() {
    releaseDockSpace();
    var region = getRegion();
    var inner = region ? region.querySelector(".cast-dock__inner") : null;
    if (!inner) {
      return;
    }
    var apply = function () {
      var height = Math.ceil(inner.getBoundingClientRect().height);
      document.documentElement.style.setProperty("--cast-dock-height", height + "px");
    };
    if (window.ResizeObserver) {
      state.dockResizeObserver = new ResizeObserver(apply);
      state.dockResizeObserver.observe(inner);
    }
    apply();
  }

  // ---- play-card state mirror ------------------------------------------------
  // The page's play cards mirror the dock's playback state for their own episode:
  // data-cast-state="playing"|"paused" drives the pause glyph, equalizer badge and
  // accent styling; the static duration yields to a live elapsed/total readout.
  // Cards stay plain DOM the manager writes to — they never hold a controller.

  function formatTime(totalSeconds) {
    if (typeof totalSeconds !== "number" || !isFinite(totalSeconds) || totalSeconds < 0) {
      return "";
    }
    var s = Math.floor(totalSeconds);
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var two = function (n) {
      return n < 10 ? "0" + n : "" + n;
    };
    return h > 0 ? h + ":" + two(m) + ":" + two(s % 60) : m + ":" + two(s % 60);
  }

  function updateCardTime() {
    var audio = state.activePayloadId ? getActiveAudio() : null;
    var text = "";
    if (audio) {
      var current = formatTime(audio.currentTime);
      var total = formatTime(audio.duration);
      text = current && total ? current + " / " + total : current;
    }
    if (text === state.lastCardTimeText) {
      return; // timeupdate fires ~4x/s; only touch the DOM on a visible change
    }
    state.lastCardTimeText = text;
    var times = document.querySelectorAll(".cast-play-card[data-cast-state] .cast-play-card__time");
    Array.prototype.forEach.call(times, function (el) {
      el.textContent = text;
      el.hidden = !text;
    });
  }

  function updateCards() {
    var audio = getActiveAudio();
    var playing = !!(audio && !audio.paused && !audio.ended);
    var cards = document.querySelectorAll(".cast-play-card[data-cast-episode-payload]");
    Array.prototype.forEach.call(cards, function (card) {
      var isActive =
        !!state.activePayloadId && card.getAttribute("data-cast-episode-payload") === state.activePayloadId;
      var label = card.querySelector(".cast-play-card__label");
      var time = card.querySelector(".cast-play-card__time");
      var button = card.querySelector(".cast-play-card__btn");
      if (!isActive) {
        card.removeAttribute("data-cast-state");
        if (label && label.getAttribute("data-cast-idle-label")) {
          label.textContent = label.getAttribute("data-cast-idle-label");
        }
        if (time) {
          time.hidden = true;
          time.textContent = "";
        }
        if (button) {
          button.removeAttribute("aria-label");
        }
        return;
      }
      card.setAttribute("data-cast-state", playing ? "playing" : "paused");
      if (label) {
        label.textContent = playing ? "Wird abgespielt" : "Pausiert";
      }
      if (button) {
        // The visible label states the status; the accessible name keeps that
        // text (label-in-name) and adds the action the click performs.
        button.setAttribute("aria-label", playing ? "Wird abgespielt – pausieren" : "Pausiert – fortsetzen");
      }
    });
    state.lastCardTimeText = null; // force the next readout to render
    updateCardTime();
  }

  // ---- dock minimize / expand -----------------------------------------------

  function syncMinifyButton(region, button) {
    var minimized = region.hasAttribute("data-cast-min");
    button.setAttribute("aria-label", minimized ? "Player vergrößern" : "Player verkleinern");
    button.setAttribute("aria-expanded", minimized ? "false" : "true");
  }

  function toggleMinimized() {
    var region = getRegion();
    if (!region) {
      return;
    }
    if (region.hasAttribute("data-cast-min")) {
      region.removeAttribute("data-cast-min");
    } else {
      region.setAttribute("data-cast-min", "");
    }
    var button = region.querySelector(".cast-dock__minify");
    if (button) {
      syncMinifyButton(region, button);
    }
    // The ResizeObserver follows the height change and shrinks/grows the
    // body's reserved space automatically.
  }

  // The active episode's card is a thin proxy for the dock: clicking it again
  // toggles pause/resume on the single live controller instead of restarting.
  function toggleActive() {
    var player = getPersistentPlayerEl();
    if (player && player.controller && typeof player.controller.toggle === "function") {
      player.controller.toggle();
      return;
    }
    var audio = getActiveAudio();
    if (audio) {
      if (audio.paused) {
        var p = audio.play();
        if (p && typeof p.catch === "function") {
          p.catch(function () {});
        }
      } else {
        audio.pause();
      }
    }
  }

  function disposeDockListeners() {
    for (var i = 0; i < state.dockDisposers.length; i++) {
      state.dockDisposers[i]();
    }
    state.dockDisposers = [];
  }

  // Mirror the dock's audio events onto the page's play cards. Scoped to the
  // current dock: disposed in teardownActive(), re-attached per build.
  function wireActiveAudio() {
    var audio = getActiveAudio();
    var generation = state.dockSeq;
    if (!audio) {
      var player = getPersistentPlayerEl();
      var initialController = player && player.controller;
      var retired = false;
      var timer = null;
      var isCurrent = function () {
        return !retired && generation === state.dockSeq && player === getPersistentPlayerEl();
      };
      var retire = function () {
        retired = true;
        window.clearTimeout(timer);
        document.removeEventListener("cast:player-ready", onReady);
        if (state.readinessCancel === retire) state.readinessCancel = null;
      };
      var onReady = function (event) {
        if (!isCurrent() || !event.detail || event.detail.playerId !== PLAYER_ID || !getActiveAudio()) {
          return;
        }
        retire();
        wireActiveAudio();
        try {
          // An async upgrade had no controller at the initial play action.
          if (player.controller && player.controller !== initialController &&
              typeof player.controller.play === "function") player.controller.play();
          updateCards();
        } catch (error) {
          showPlayerError(error);
        }
      };
      document.addEventListener("cast:player-ready", onReady);
      timer = window.setTimeout(function () {
        var current = isCurrent();
        retire();
        if (current) showPlayerError(new Error("Player readiness deadline exceeded"));
      }, PLAYER_READY_TIMEOUT_MS);
      state.readinessCancel = retire;
      state.dockDisposers.push(retire);
      return;
    }
    var onState = function () {
      updateCards();
    };
    var onTime = function () {
      updateCardTime();
    };
    var onError = function () {
      if (generation !== state.dockSeq || audio !== getActiveAudio() || state.closeCancel) {
        return;
      }
      showPlayerError(audio.error || new Error("Audio media load failed"), "Das Audio konnte nicht geladen werden. ");
    };
    audio.addEventListener("error", onError);
    audio.addEventListener("play", onState);
    audio.addEventListener("pause", onState);
    audio.addEventListener("ended", onState);
    audio.addEventListener("timeupdate", onTime);
    audio.addEventListener("durationchange", onTime);
    state.dockDisposers.push(function () {
      audio.removeEventListener("error", onError);
      audio.removeEventListener("play", onState);
      audio.removeEventListener("pause", onState);
      audio.removeEventListener("ended", onState);
      audio.removeEventListener("timeupdate", onTime);
      audio.removeEventListener("durationchange", onTime);
    });
  }

  function teardownActive() {
    state.dockSeq += 1;
    var region = getRegion();
    if (!region) {
      return;
    }
    disposeDockListeners();
    // Removing the children synchronously fires disconnectedCallback on the
    // <cast-audio-player> (controller.destroy + unregister) and the panels, so
    // no controller/listener leaks across a switch and the registry is clear
    // before the replacement registers under the same id (no duplicate-id
    // warning).
    region.replaceChildren();
  }

  function resetFailedDock(error) {
    state.lastDockError = error;
    // Removing connected children runs their public disconnect cleanup,
    // including partially connected player/controllers and panel listeners.
    // Never let a secondary cleanup error replace the original failure.
    try {
      teardownActive();
    } catch (cleanupError) {
      // Preserve the initiating failure below.
    }
    var region = getRegion();
    region.hidden = true;
    region.removeAttribute("data-cast-active");
    region.classList.remove("cast-vt-active");
    document.body.classList.remove("cast-dock-open");
    state.activePayloadId = null;
    state.activeAudioId = null;
    state.activeOpener = null;
    clearMorphNames();
    releaseDockSpace();
    updateCards();
  }

  function showPlayerError(error, text) {
    var payloadId = state.activePayloadId;
    var opener = state.activeOpener;
    // Keep the dock's own payload copy: after enhanced navigation the page may
    // no longer publish this episode, and Retry must still rebuild it.
    var payload = parsePayload(DATA_ID);
    resetFailedDock(error);
    var region = getRegion();
    var message = document.createElement("div");
    message.className = "cast-dock__inner";
    message.setAttribute("role", "alert");
    message.textContent = text || "Der Audio-Player konnte nicht gestartet werden. ";
    var retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Erneut versuchen";
    var onRetry = function () { activate(payloadId, opener, payload); };
    retry.addEventListener("click", onRetry);
    message.appendChild(retry);
    var close = document.createElement("button");
    close.type = "button";
    close.className = "cast-dock__close";
    close.setAttribute("aria-label", "Player schließen");
    close.innerHTML = CLOSE_ICON;
    close.addEventListener("click", closeDock);
    message.appendChild(close);
    state.dockDisposers.push(function () {
      retry.removeEventListener("click", onRetry);
      close.removeEventListener("click", closeDock);
    });
    region.appendChild(message);
    region.hidden = false;
    document.body.classList.add("cast-dock-open");
    reserveDockSpace();
  }

  // Build the dock chrome (poster + title + close) and the single live player
  // from a published episode payload, reveal the dock, and start playback.
  // Returns whether the dock was already active (an in-place episode switch),
  // so the caller can avoid re-animating the dock entrance on a switch.
  function buildActiveDock(payloadId, payload, opts) {
    // Custom-element reactions report exceptions to window instead of throwing
    // from appendChild/createElement. Observe only this synchronous build; do
    // not hide the browser's original error report or capture later work.
    var connectionError = null;
    var onError = function (event) {
      if (!connectionError && event.error) {
        connectionError = event.error;
      }
    };
    window.addEventListener("error", onError);
    try {
      var wasActive = constructActiveDock(payloadId, payload, opts, {
        // Errors from tearing down the previous dock are not failures of the
        // new build: observe only from the moment the new dock is attached.
        begin: function () {
          connectionError = null;
        },
        check: function () {
          if (connectionError) {
            throw connectionError;
          }
        }
      });
      if (connectionError) {
        throw connectionError;
      }
      state.lastDockError = null;
      return wasActive;
    } catch (error) {
      state.lastDockError = connectionError || error;
      resetFailedDock(state.lastDockError);
      throw state.lastDockError;
    } finally {
      window.removeEventListener("error", onError);
    }
  }

  function constructActiveDock(payloadId, payload, opts, connection) {
    var region = getRegion();
    if (!region) {
      return false;
    }
    var wasActive = region.getAttribute("data-cast-active") === "true";
    var data = payload.data || {};

    teardownActive();
    state.switchCount += 1;

    // Centred floating card; the region itself is the full-width fixed positioner.
    var inner = document.createElement("div");
    inner.className = "cast-dock__inner";

    var header = document.createElement("div");
    header.className = "cast-dock__header";
    if (data.poster) {
      var poster = document.createElement("img");
      poster.className = "cast-dock__poster";
      poster.src = data.poster;
      poster.alt = "";
      header.appendChild(poster);
    }
    var meta = document.createElement("div");
    meta.className = "cast-dock__meta";
    var title = document.createElement("span");
    title.className = "cast-dock__title";
    title.textContent = data.title || "";
    meta.appendChild(title);
    if (data.subtitle) {
      var subtitle = document.createElement("span");
      subtitle.className = "cast-dock__subtitle";
      subtitle.textContent = data.subtitle;
      meta.appendChild(subtitle);
    }
    header.appendChild(meta);
    // Minimize/expand: collapses the dock to a one-row strip (poster, title,
    // play, elapsed) and back. The attribute lives on the REGION, so the choice
    // survives episode switches (the inner is rebuilt, the region is not).
    var minify = document.createElement("button");
    minify.type = "button";
    minify.className = "cast-dock__minify";
    minify.innerHTML = MINIFY_ICON;
    minify.addEventListener("click", toggleMinimized);
    header.appendChild(minify);
    var close = document.createElement("button");
    close.type = "button";
    close.className = "cast-dock__close";
    close.setAttribute("aria-label", "Player schließen");
    close.innerHTML = CLOSE_ICON;
    close.addEventListener("click", closeDock);
    header.appendChild(close);
    syncMinifyButton(region, minify);

    var dataScript = document.createElement("script");
    dataScript.type = "application/json";
    dataScript.id = DATA_ID;
    dataScript.textContent = payload.raw;

    var player = document.createElement("cast-audio-player");
    player.id = PLAYER_ID;
    player.setAttribute("data-payload", DATA_ID);
    // The translations django-cast renders for the player itself.
    player.setAttribute("data-texts", region.getAttribute("data-texts") || "");

    var panels = document.createElement("div");
    panels.className = "cast-player__panels";
    var transcript = document.createElement("cast-transcript");
    transcript.setAttribute("for", PLAYER_ID);
    var chapters = document.createElement("cast-chapters");
    chapters.setAttribute("for", PLAYER_ID);
    chapters.setAttribute("data-mode", "list");
    panels.appendChild(transcript);
    panels.appendChild(chapters);

    // Append the payload + player first (upgrades synchronously: connectedCallback
    // builds the controller and dispatches cast:player-ready), then the panels so
    // they resolve the freshly-registered controller.
    inner.appendChild(header);
    inner.appendChild(dataScript);
    inner.appendChild(player);
    inner.appendChild(panels);
    // Plain CSS entrance for the non-VT path only (first open, not a switch); the
    // View Transition path passes rise:false and animates the entrance itself.
    if (opts && opts.rise && !wasActive) {
      inner.className += " cast-rise";
    }
    connection.begin();
    region.appendChild(inner);
    connection.check();
    region.hidden = false;
    region.setAttribute("data-cast-active", "true");
    document.body.classList.add("cast-dock-open");

    // Set manager state HERE (not in activate()), so in the deferred View
    // Transition path it is written together with the dock that actually exists.
    state.activeOpener = opts && opts.opener;
    state.activePayloadId = payloadId;
    state.activeAudioId = typeof data.audioId === "number" ? data.audioId : null;

    // Start playback through the controller the element exposed on connect.
    // applyStartAt() inside the element already honours ?t=<seconds>.
    if (player.controller && typeof player.controller.play === "function") {
      player.controller.play();
    } else {
      var btn = player.querySelector(".cast-player__play");
      if (btn) {
        btn.click();
      }
    }
    // Track the dock's real height for the body's space reservation, and mirror
    // the new playback state onto the page's play cards.
    reserveDockSpace();
    wireActiveAudio();
    updateCards();
    return wasActive;
  }

  // Activate an episode. Called only on an explicit "play this episode" action.
  // When the View Transitions API is available (and motion is allowed) the play
  // card's poster glides into the dock; otherwise the dock just builds/reveals.
  function activate(payloadId, sourceButton, retryPayload) {
    var payload = retryPayload || parsePayload(payloadId);
    var region = getRegion();
    if (!payload || !region) {
      return;
    }

    if (state.readinessCancel) state.readinessCancel();

    // Neutralise any in-flight close synchronously — before the (deferred) View
    // Transition callback — so its finish() can't null manager state or tear down
    // the dock we are about to build.
    cancelPendingClose();
    var myVt = (state.vtSeq += 1);
    clearMorphNames();
    region.classList.remove("cast-vt-active");

    if (!document.startViewTransition || prefersReducedMotion()) {
      // No View Transition: the dock gets a plain CSS rise on first open (the
      // media query suppresses it under reduced motion anyway).
      buildActiveDock(payloadId, payload, { rise: !prefersReducedMotion(), opener: sourceButton });
      return;
    }

    // Morph the clicked card into the dock (and its poster into the dock poster
    // as a nested pair). A view-transition-name is unique per snapshot, so it
    // lives on the card in the OLD snapshot and is moved onto the dock in the
    // NEW snapshot, then cleared when finished. A second activate supersedes the
    // first: bump the generation and clear any names a still-in-flight prior
    // transition holds, so this snapshot is unique.
    var sourcePoster = cardPosterFor(sourceButton);
    var sourceCard = cardFor(sourceButton);
    if (sourcePoster) {
      sourcePoster.style.viewTransitionName = "cast-vt-poster";
      state.vtSourcePoster = sourcePoster;
    }
    if (sourceCard) {
      sourceCard.style.viewTransitionName = "cast-vt-card";
      state.vtSourceCard = sourceCard;
    }
    region.classList.add("cast-vt-active");

    var updateRan = false;
    var update = function () {
      // The latest activation or close owns every dock mutation, including
      // source morph names: callbacks may run after a newer explicit action.
      if (myVt !== state.vtSeq || updateRan) {
        return;
      }
      updateRan = true;
      if (sourcePoster) {
        sourcePoster.style.viewTransitionName = "";
      }
      if (state.vtSourcePoster === sourcePoster) {
        state.vtSourcePoster = null;
      }
      if (sourceCard) {
        sourceCard.style.viewTransitionName = "";
      }
      if (state.vtSourceCard === sourceCard) {
        state.vtSourceCard = null;
      }
      // The VT animates the entrance; never also run the CSS rise.
      var wasActive = buildActiveDock(payloadId, payload, { rise: false, opener: sourceButton });
      var dockPoster = region.querySelector(".cast-dock__poster");
      if (dockPoster) {
        dockPoster.style.viewTransitionName = "cast-vt-poster";
      }
      // First open: the dock inner is the card's morph target (the card grows
      // into the player); without a card source it falls back to the rise
      // entrance. An in-place switch only crossfades.
      if (!wasActive) {
        var inner = region.querySelector(".cast-dock__inner");
        if (inner) {
          inner.style.viewTransitionName = sourceCard ? "cast-vt-card" : "cast-vt-dock";
        }
      }
    };

    var cleanup = function () {
      // A newer transition (or its clearMorphNames) now owns the dock; do not
      // strip its names/class.
      if (myVt !== state.vtSeq) {
        return;
      }
      region.classList.remove("cast-vt-active");
      clearMorphNames();
    };
    var fallback = function () {
      if (myVt !== state.vtSeq) {
        return;
      }
      cleanup();
      if (!updateRan) {
        updateRan = true;
        buildActiveDock(payloadId, payload, { rise: !prefersReducedMotion(), opener: sourceButton });
      }
    };
    try {
      var transition = document.startViewTransition(update);
      // ready can reject even when the update succeeds (e.g. skipped animation).
      if (transition.ready) {
        transition.ready.catch(function () {});
      }
      if (transition.updateCallbackDone) {
        transition.updateCallbackDone.catch(fallback);
      }
      transition.finished.then(cleanup, fallback);
    } catch (err) {
      fallback();
    }
  }

  function restoreDockFocus(payloadId, opener) {
    if (opener && opener.isConnected && !opener.disabled && isVisible(opener)) {
      opener.focus({ preventScroll: true });
      return;
    }
    // Enhanced navigation may have replaced the original card. Match the
    // current episode action by value, without interpolating a CSS selector.
    var buttons = document.querySelectorAll("[data-cast-play]");
    for (var i = 0; i < buttons.length; i++) {
      var button = buttons[i];
      if (button.getAttribute("data-cast-play") === payloadId && !button.disabled && isVisible(button)) {
        button.focus({ preventScroll: true });
        return;
      }
    }
    var content = document.getElementById(PAGING_ID) || document.querySelector("main");
    if (content) {
      focusHeading(content);
    }
  }

  // Dismiss the dock entirely: stop + unmount the single live player (zero live
  // players), distinct from pause (which keeps the player alive). Animates out
  // unless reduced motion is preferred.
  function closeDock() {
    if (state.readinessCancel) state.readinessCancel();
    var region = getRegion();
    if (!region) {
      return;
    }
    state.vtSeq += 1;
    clearMorphNames();
    region.classList.remove("cast-vt-active");
    if (state.closeCancel) state.closeCancel();
    var myClose = (state.closeSeq += 1);
    var finish = function () {
      // No-op if a re-activation (or a newer close) has superseded this one.
      if (myClose !== state.closeSeq) {
        return;
      }
      cancelPendingClose();
      // Decide before unmounting, and respect focus moved away during close.
      var restoreFocus = region.contains(document.activeElement);
      var payloadId = state.activePayloadId;
      var opener = state.activeOpener;
      teardownActive();
      region.hidden = true;
      region.removeAttribute("data-cast-active");
      region.removeAttribute("data-cast-min"); // a future dock starts expanded
      document.body.classList.remove("cast-dock-open");
      state.activePayloadId = null;
      state.activeAudioId = null;
      state.activeOpener = null;
      releaseDockSpace();
      updateCards();
      if (restoreFocus) {
        restoreDockFocus(payloadId, opener);
      }
    };
    var inner = region.querySelector(".cast-dock__inner");
    if (prefersReducedMotion() || !inner) {
      finish();
      return;
    }
    region.setAttribute("data-cast-closing", "");
    var onEnd = function (event) {
      if (event.target === inner && event.animationName === "cast-dock-sink") finish();
    };
    inner.addEventListener("animationend", onEnd);
    var timer = window.setTimeout(finish, 400); // fallback if animationend never fires
    state.closeCancel = function () {
      inner.removeEventListener("animationend", onEnd);
      window.clearTimeout(timer);
      state.closeCancel = null;
    };
  }

  // Wire every page-published "play this episode" action to the manager. Old
  // handlers are disposed first so navigations never leak listeners.
  function wirePlayButtons() {
    for (var i = 0; i < state.pageDisposers.length; i++) {
      state.pageDisposers[i]();
    }
    state.pageDisposers = [];

    var buttons = document.querySelectorAll("[data-cast-play]");
    Array.prototype.forEach.call(buttons, function (button) {
      var payloadId = button.getAttribute("data-cast-play");
      var handler = function (event) {
        event.preventDefault();
        var region = getRegion();
        var dockActive = !!region && region.getAttribute("data-cast-active") === "true";
        if (dockActive && payloadId === state.activePayloadId) {
          // This episode is already in the dock: the card acts as a pause/resume
          // proxy instead of restarting playback.
          toggleActive();
          return;
        }
        activate(payloadId, button);
      };
      button.addEventListener("click", handler);
      state.pageDisposers.push(function () {
        button.removeEventListener("click", handler);
      });
    });
    // Fresh cards (initial load, enhanced nav, htmx pagination) must immediately
    // reflect the dock's current episode/state.
    updateCards();
  }

  // ---- enhanced navigation --------------------------------------------------

  function isPublicLink(anchor) {
    if (!anchor || anchor.tagName !== "A") {
      return false;
    }
    var href = anchor.getAttribute("href");
    if (!href) {
      return false;
    }
    if (anchor.hasAttribute("download")) {
      return false;
    }
    var target = anchor.getAttribute("target");
    if (target && target !== "_self") {
      return false;
    }
    // Already an htmx-driven control (e.g. pagination) -> leave to htmx.
    var attrs = anchor.attributes;
    for (var i = 0; i < attrs.length; i++) {
      var name = attrs[i].name;
      if (name.indexOf("hx-") === 0 || name.indexOf("data-hx-") === 0) {
        return false;
      }
    }
    if (anchor.closest("[data-no-boost], [data-hx-get], [hx-get], form")) {
      return false;
    }
    var url;
    try {
      url = new URL(anchor.href, window.location.href);
    } catch (err) {
      return false;
    }
    return isEnhanceableUrl(url);
  }

  // The public-navigation policy for a URL: same origin as this document and
  // not one of the excluded (admin/account/media/feed/download) routes. Applied
  // to the clicked link AND to the final URL a fetch ended up at, because a
  // public link may redirect to a login/admin page or to another origin.
  function isEnhanceableUrl(url) {
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return false;
    }
    if (url.origin !== window.location.origin) {
      return false; // external
    }
    var path = url.pathname.toLowerCase();
    for (var p = 0; p < EXCLUDED_PREFIXES.length; p++) {
      if (path === EXCLUDED_PREFIXES[p] || path.indexOf(EXCLUDED_PREFIXES[p] + "/") === 0) {
        return false;
      }
    }
    for (var s = 0; s < EXCLUDED_SUFFIXES.length; s++) {
      if (path.endsWith(EXCLUDED_SUFFIXES[s])) {
        return false;
      }
    }
    if (path.indexOf("/feed") !== -1) {
      return false;
    }
    return true;
  }

  function isVisible(el) {
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  }

  function focusHeading(container) {
    var headings = container.querySelectorAll("h1");
    var visibleH1 = null;
    for (var i = 0; i < headings.length; i++) {
      if (isVisible(headings[i])) {
        visibleH1 = headings[i];
        break;
      }
    }
    if (visibleH1) {
      if (!visibleH1.hasAttribute("tabindex")) {
        visibleH1.setAttribute("tabindex", "-1");
      }
      visibleH1.focus({ preventScroll: true });
    } else {
      container.setAttribute("tabindex", "-1");
      container.focus({ preventScroll: true });
    }
  }

  function focusDestination(container, url) {
    var fragment = new URL(url, window.location.href).hash.slice(1);
    var target = null;
    if (fragment) {
      try {
        fragment = decodeURIComponent(fragment);
      } catch (err) {
        // A malformed escape is still a possible literal element id.
      }
      target = document.getElementById(fragment);
      if (!target) {
        var named = document.getElementsByName(fragment);
        for (var i = 0; i < named.length; i++) {
          if (named[i].tagName === "A") {
            target = named[i];
            break;
          }
        }
      }
    }
    if (target) {
      if (!target.hasAttribute("tabindex")) {
        target.setAttribute("tabindex", "-1");
      }
      target.scrollIntoView();
      target.focus({ preventScroll: true });
    } else {
      window.scrollTo(0, 0);
      focusHeading(container);
    }
  }

  // After #paging-area content changes (initial load or enhanced nav), re-wire
  // the new page's play actions and re-process htmx-driven controls in it.
  function onContentReady() {
    wirePlayButtons();
    var paging = document.getElementById(PAGING_ID);
    if (paging && window.htmx && typeof window.htmx.process === "function") {
      window.htmx.process(paging);
    }
  }

  var navToken = 0;
  var pendingNavigation = null;
  // Address of the page the swap target shows. After back/forward the address
  // bar is already at the destination while the old content is still in place.
  var displayedUrl = window.location.href;

  function rememberDisplayedUrl() {
    displayedUrl = window.location.href;
    syncThemeReturnAddress();
  }

  // The theme menu stands outside the swap target and sends the address to come
  // back to. Without this, choosing a theme returned to the page loaded first.
  function syncThemeReturnAddress() {
    var themes = document.querySelectorAll('form [name="template_base_dir"]');
    Array.prototype.forEach.call(themes, function (field) {
      var next = field.form && field.form.querySelector('input[name="next"]');
      if (next) {
        next.value = window.location.pathname + window.location.search;
      }
    });
  }

  // Clear the old deadline and relinquish ownership before abort dispatches
  // synchronous listeners. Callers advance navToken before cancelling.
  function cancelPendingNavigation() {
    var navigation = pendingNavigation;
    if (navigation) {
      navigation.settle();
      if (navigation.controller) {
        navigation.controller.abort();
      }
    }
  }

  function invalidateNavigation() {
    ++navToken;
    cancelPendingNavigation();
  }

  function onExternalSwap(event) {
    if (event.defaultPrevented || (event.detail && event.detail.shouldSwap === false)) {
      return;
    }
    var target = event.detail && (event.detail.target || event.detail.elt);
    var paging = document.getElementById(PAGING_ID);
    if (target && paging && (target === paging || target.contains(paging) || paging.contains(target))) {
      invalidateNavigation();
    }
  }

  function sameUrlIgnoringHash(a, b) {
    try {
      var first = new URL(a, window.location.href);
      var second = new URL(b, window.location.href);
      first.hash = "";
      second.hash = "";
      return first.href === second.href;
    } catch (err) {
      return false;
    }
  }

  function cancelNavigationBody(stream) {
    if (!stream || typeof stream.cancel !== "function") {
      return;
    }
    try {
      // The cancellation hook can reject or stay pending independently of navigation.
      Promise.resolve(stream.cancel()).catch(function () {});
    } catch (error) {
      // A synchronous cleanup error must not replace the admission outcome.
    }
  }

  async function readNavigationHtml(response) {
    var declared = Number(response.headers.get("content-length"));
    if (declared > NAV_MAX_BYTES) {
      cancelNavigationBody(response.body);
      throw new Error("Enhanced navigation HTML exceeds byte budget");
    }
    // Never fall back to text(): it buffers an unbounded body before admission.
    if (!response.body || !response.body.getReader) {
      throw new Error("Enhanced navigation requires a readable body");
    }
    var reader = response.body.getReader();
    var decoder = new TextDecoder("utf-8", { fatal: true });
    var parts = [];
    var total = 0;
    try {
      while (true) {
        var chunk = await reader.read();
        if (chunk.done) {
          parts.push(decoder.decode());
          return parts.join("");
        }
        total += chunk.value.byteLength;
        if (total > NAV_MAX_BYTES) {
          throw new Error("Enhanced navigation HTML exceeds byte budget");
        }
        parts.push(decoder.decode(chunk.value, { stream: true }));
      }
    } catch (error) {
      cancelNavigationBody(reader);
      throw error;
    } finally {
      reader.releaseLock();
    }
  }

  // The <title> can carry its own language (pp newsletter pages in their
  // fallback language): take it over with the text, drop a stale one.
  function syncTitleLanguage(doc) {
    var live = document.head && document.head.querySelector("title");
    if (!live) {
      return;
    }
    var incoming = doc.head && doc.head.querySelector("title");
    var lang = incoming && incoming.getAttribute("lang");
    if (lang) {
      live.setAttribute("lang", lang);
    } else {
      live.removeAttribute("lang");
    }
  }

  // Feed autodiscovery links (docs/seo.rst) belong to the page they came
  // with: take the destination's set over, none when it has none (flat pages).
  var FEED_ALTERNATES = 'link[rel~="alternate"][type="application/rss+xml"],' +
    'link[rel~="alternate"][type="application/atom+xml"]';

  function syncFeedAlternates(doc) {
    var head = document.head;
    if (!head || !doc.head) {
      return;
    }
    var stale = head.querySelectorAll(FEED_ALTERNATES);
    for (var i = 0; i < stale.length; i++) {
      stale[i].parentNode.removeChild(stale[i]);
    }
    var incoming = doc.head.querySelectorAll(FEED_ALTERNATES);
    for (var j = 0; j < incoming.length; j++) {
      head.appendChild(document.importNode(incoming[j], false));
    }
  }

  // bootstrap5 has the search button in the navigation bar, outside the swap
  // target, but only on lists: their content holds the dialog it opens. The
  // dialog looks for its button when it is connected, so call this before.
  function syncSearchTrigger(doc) {
    var actions = document.querySelector(".cast-nav-actions");
    if (!actions) {
      return;
    }
    var stale = actions.querySelector("[data-cast-search-trigger]");
    if (stale) {
      actions.removeChild(stale.closest("li"));
    }
    var incoming = doc.querySelector(".cast-nav-actions [data-cast-search-trigger]");
    if (incoming) {
      actions.insertBefore(document.importNode(incoming.closest("li"), true), actions.firstChild);
    }
  }

  function navigateTo(url, options) {
    var push = !options || options.push !== false;
    var token = ++navToken;
    cancelPendingNavigation(); // a newer navigation supersedes (and aborts) the old one
    if (token !== navToken) {
      return; // an abort listener started a newer navigation
    }
    var controller = typeof AbortController === "function" ? new AbortController() : null;
    var navigation = { controller: controller, settle: settle };
    var deadline = null;
    pendingNavigation = navigation;
    // The URL the history entry / address bar must reflect. When the server
    // redirects the fetch (e.g. "/" -> "/show/"), this becomes the *final*
    // served URL: otherwise the address bar keeps the pre-redirect URL while
    // showing the redirected content, and later *relative* links (htmx
    // pagination's "?page=N") resolve against the wrong base — hitting the
    // home redirect, which drops the query string and bounces back to page 1.
    var finalUrl = url;
    function isCurrent() {
      return token === navToken && pendingNavigation === navigation;
    }

    function settle() {
      if (deadline !== null) {
        window.clearTimeout(deadline);
        deadline = null;
      }
      if (pendingNavigation === navigation) {
        pendingNavigation = null;
      }
    }

    // Hand the navigation back to the browser (full document load).
    function fullLoad() {
      if (!isCurrent()) {
        return;
      }
      settle();
      if (controller) {
        controller.abort(); // stop downloading a response we will not use
      }
      if (token !== navToken) {
        return; // abort dispatch can supersede this fallback
      }
      if (finalUrl === window.location.href) {
        // Assigning the active history URL with a fragment only scrolls; force
        // a document load so a failed popstate cannot leave stale content.
        window.location.reload();
      } else {
        window.location.assign(finalUrl);
      }
    }

    // Whole-navigation deadline (headers AND body): a stalled response must not
    // leave the clicked destination unreachable.
    deadline = window.setTimeout(fullLoad, NAV_TIMEOUT_MS);

    var fetchOptions = { headers: { "X-Cast-Enhanced-Nav": "1" }, credentials: "same-origin" };
    if (controller) {
      fetchOptions.signal = controller.signal;
    }
    fetch(url, fetchOptions)
      .then(function (response) {
        if (!isCurrent()) {
          cancelNavigationBody(response.body);
          return null; // superseded by a newer navigation, or already handed back
        }
        var requested = new URL(url, window.location.href);
        if (requested.hash && response.redirected) {
          // Fetch hides fragments in response.url, including an explicit
          // fragment on Location. Let native navigation inherit/override it.
          fullLoad();
          return null;
        }
        if (response.url) {
          var responseUrl = new URL(response.url, window.location.href);
          responseUrl.hash = requested.hash;
          finalUrl = responseUrl.href;
        }
        // Revalidate where the request ENDED UP before reading its body: a
        // redirect may have left this origin or landed on an excluded route
        // (login, admin, ...). Those are never imported as public content.
        var destination;
        try {
          destination = new URL(finalUrl, window.location.href);
        } catch (err) {
          destination = null;
        }
        if (!destination || !isEnhanceableUrl(destination)) {
          fullLoad();
          return null;
        }
        var contentType = response.headers.get("content-type") || "";
        if (!response.ok || contentType.indexOf("text/html") === -1) {
          fullLoad();
          return null;
        }
        return readNavigationHtml(response);
      })
      .then(function (text) {
        if (text === null || text === undefined || !isCurrent()) {
          return;
        }
        var doc = new DOMParser().parseFromString(text, "text/html");
        var assetMarker = 'meta[name="cast-navigation-assets"]';
        var loadedAssets = document.querySelector(assetMarker);
        var requiredAssets = doc.querySelector(assetMarker);
        if (!loadedAssets || !requiredAssets || !loadedAssets.content.trim() ||
            loadedAssets.content !== requiredAssets.content) {
          fullLoad();
          return;
        }
        var incoming = doc.getElementById(PAGING_ID);
        var current = document.getElementById(PAGING_ID);
        if (!incoming || !current) {
          fullLoad(); // no enhanced target -> full load fallback
          return;
        }
        // Synchronous from here on, so the deadline cannot fire in between. The
        // navigation is settled only once the swap is complete: if anything
        // below throws (e.g. pushState), the catch still does a full load.
        var adopted = document.importNode(incoming, true);
        if (!isCurrent()) {
          return;
        }
        if (push) {
          // Take over an entry of another owner before leaving it. After list
          // pagination it is htmx's, but htmx does not see the page pushed here:
          // on Back it would restore the wrong content and replace the player
          // along with it. An entry without state stays the browser's own.
          var leaving = window.history.state;
          if (leaving && leaving.castNav !== true) {
            window.history.replaceState({ castNav: true }, "", window.location.href);
          }
          window.history.pushState({ castNav: true }, "", finalUrl);
        } else if (finalUrl !== window.location.href) {
          // Back/forward to an entry whose URL now redirects: correct THIS
          // entry's URL in place (same state, no new entry) so the address bar
          // and relative links match the displayed page.
          window.history.replaceState(window.history.state, "", finalUrl);
        }
        rememberDisplayedUrl();
        syncSearchTrigger(doc);
        // Set the destination base before any connectedCallback or media load.
        // Retire htmx-owned polling/extensions/listeners: a synchronous "delete"
        // swap runs htmx's element cleanup (htmx:beforeCleanupElement) before
        // detaching; htmx.remove() alone only detaches the node.
        var parent = current.parentNode;
        var next = current.nextSibling;
        if (window.htmx && typeof window.htmx.swap === "function") {
          window.htmx.swap(current, "", { swapStyle: "delete", swapDelay: 0, transition: false });
          parent.insertBefore(adopted, next);
        } else if (window.htmx && typeof window.htmx.remove === "function") {
          window.htmx.remove(current);
          parent.insertBefore(adopted, next);
        } else {
          current.replaceWith(adopted);
        }
        if (doc.title) {
          // Text and language of the title change together.
          document.title = doc.title;
          syncTitleLanguage(doc);
        }
        syncFeedAlternates(doc);
        onContentReady();
        // Cleanup, connection and processing callbacks can start a newer
        // navigation. Finish connecting the replacement before yielding focus.
        if (isCurrent()) {
          focusDestination(adopted, finalUrl);
        }
        settle();
      })
      .catch(function () {
        fullLoad(); // no-op when superseded: an old abort never navigates away
      });
  }

  function onClick(event) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    var anchor = event.target.closest ? event.target.closest("a") : null;
    if (!isPublicLink(anchor)) {
      return;
    }
    var destination = new URL(anchor.href, window.location.href);
    if (anchor.getAttribute("href").charAt(0) === "#" ||
        (destination.hash && sameUrlIgnoringHash(destination.href, window.location.href))) {
      invalidateNavigation();
      return; // let the browser scroll/focus the newer same-document intent
    }
    event.preventDefault();
    navigateTo(anchor.href, { push: true });
  }

  function onPopState(event) {
    // Handle the history entries WE created (enhanced navigation marks them
    // with {castNav: true}, including the initial replaceState). Entries created
    // by htmx (e.g. list pagination) are left to their own handler, so we never
    // compete with htmx's history restoration. An entry without any state is the
    // browser's own, made by a same-page fragment link: nobody else loads its
    // page, so do it here unless that page is still the displayed one. The
    // persistent player region is never touched, so audio keeps advancing.
    var ours = event.state
      ? event.state.castNav === true
      : !sameUrlIgnoringHash(displayedUrl, window.location.href);
    if (!ours) {
      invalidateNavigation();
      return;
    }
    navigateTo(window.location.href, { push: false });
  }

  // ---- diagnostics (tests) --------------------------------------------------

  function installDiagnostics() {
    window.__castPersistentAudioDebug = {
      get activePayloadId() {
        return state.activePayloadId;
      },
      get activeAudioId() {
        return state.activeAudioId;
      },
      get lastDockError() {
        return state.lastDockError;
      },
      get switchCount() {
        return state.switchCount;
      },
      get listenerDisposerCount() {
        return state.pageDisposers.length;
      },
      hostCount: function () {
        return document.querySelectorAll("cast-audio-player").length;
      },
      audioCount: function () {
        return document.querySelectorAll("cast-audio-player audio").length;
      },
      getActiveAudio: getActiveAudio,
      getActivePlayer: getPersistentPlayerEl,
      // Map of payload id -> data-cast-state (null when idle) for every play
      // card on the page; lets tests assert the now-playing mirror.
      cardStates: function () {
        var out = {};
        var cards = document.querySelectorAll(".cast-play-card[data-cast-episode-payload]");
        Array.prototype.forEach.call(cards, function (card) {
          out[card.getAttribute("data-cast-episode-payload")] = card.getAttribute("data-cast-state");
        });
        return out;
      },
      // The reserved dock height custom property ("" when no dock is open).
      dockHeight: function () {
        return document.documentElement.style.getPropertyValue("--cast-dock-height");
      },
      isMinimized: function () {
        var region = getRegion();
        return !!region && region.hasAttribute("data-cast-min");
      },
    };
  }

  // ---- init -----------------------------------------------------------------

  function init() {
    var region = getRegion();
    if (!region) {
      return; // persistent flag disabled / region absent
    }
    // Theme-declared content swap target (pp: paging-area, bootstrap5: main-content).
    PAGING_ID = region.getAttribute("data-cast-swap-target") || PAGING_ID;
    var navTimeout = Number(region.getAttribute("data-cast-nav-timeout-ms"));
    if (isFinite(navTimeout) && navTimeout > 0) {
      NAV_TIMEOUT_MS = navTimeout;
    }
    var readyTimeout = Number(region.getAttribute("data-cast-player-ready-timeout-ms"));
    if (isFinite(readyTimeout) && readyTimeout > 0) {
      PLAYER_READY_TIMEOUT_MS = readyTimeout;
    }
    installDiagnostics();
    document.addEventListener("click", onClick);
    window.addEventListener("popstate", onPopState);
    // Re-wire play actions after any htmx swap (e.g. list pagination) that may
    // bring new [data-cast-play] buttons into #paging-area. Enhanced navigation
    // calls onContentReady() itself; this covers htmx-driven swaps too.
    document.body.addEventListener("htmx:afterSettle", wirePlayButtons);
    // Only htmx owns these lifecycle events; our synchronous replaceWith /
    // process calls do not emit swap events and cannot cancel themselves.
    document.body.addEventListener("htmx:beforeRequest", onExternalSwap);
    document.body.addEventListener("htmx:beforeSwap", onExternalSwap);
    document.body.addEventListener("htmx:historyRestore", invalidateNavigation);
    // htmx moves the address (list pagination) or restores a page itself.
    document.body.addEventListener("htmx:pushedIntoHistory", rememberDisplayedUrl);
    document.body.addEventListener("htmx:replacedInHistory", rememberDisplayedUrl);
    document.body.addEventListener("htmx:historyRestore", rememberDisplayedUrl);
    // Seed the initial history entry so the first back lands here cleanly.
    if (window.history.state == null) {
      window.history.replaceState({ castNav: true }, "", window.location.href);
    }
    onContentReady();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

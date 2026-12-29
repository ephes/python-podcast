// Small transport/event oracle; browser fixtures cover real DOM and native focus.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

async function main() {
  let click;
  let parsed = 0;
  let parsedText;
  let swapped = 0;
  let cancelled = 0;
  let focused = 0;
  const assigned = [];
  const region = {getAttribute: () => null, querySelector: () => null};
  const paging = {replaceWith: () => { swapped++; }, querySelectorAll: () => [],
    setAttribute() {}, focus() { focused++; }};
  const window = {
    location: {href: 'https://podcast.invalid/page/a', origin: 'https://podcast.invalid',
      assign: url => assigned.push(url)},
    history: {state: {castNav: true}, pushState(state, title, url) { window.location.href = url; }},
    setTimeout, clearTimeout, addEventListener() {}, scrollTo() {}
  };
  paging.parentNode = {insertBefore() { swapped++; assert.equal(window.location.href, 'https://podcast.invalid/page/b'); }};
  paging.nextSibling = null;
  const document = {
    querySelector: selector => selector.startsWith('meta') ? {content: 'fixture-v1'} : null,
    readyState: 'complete', body: {addEventListener() {}},
    getElementById: id => id === 'cast-persistent-player' ? region : paging,
    querySelectorAll: () => [], importNode: node => node,
    addEventListener: (name, handler) => { if (name === 'click') click = handler; }
  };
  let release;
  let signal;
  let responseBody;
  const mode = process.argv[3];
  if (mode === 'cleanup') window.htmx = {process() {}, remove() { assert.fail('remove() skips htmx cleanup'); },
    swap(node, content, spec) {
      assert.equal(node, paging);
      assert.equal(content, '');
      // spec comes from the vm realm; compare its fields, not its prototype.
      assert.equal(JSON.stringify(spec), JSON.stringify({swapStyle: 'delete', swapDelay: 0, transition: false}));
      cancelled++;
    }};
  const reentrant = mode.startsWith('deadline-');
  const pendingCancel = mode.startsWith('pending-cancel-');
  let rejectCancel;
  const cancel = () => {
    cancelled++;
    return new Promise((resolve, reject) => { rejectCancel = reject; });
  };
  const deadlines = new Map();
  let deadlineId = 0;
  let secondSignal;
  if (reentrant || pendingCancel) {
    window.setTimeout = callback => { deadlines.set(++deadlineId, callback); return deadlineId; };
    window.clearTimeout = id => deadlines.delete(id);
  }
  if (reentrant) {
    window.htmx = {
      swap() { if (mode === 'deadline-cleanup') dispatch('/stall'); },
      process() { if (mode === 'deadline-process' && swapped) dispatch('/stall'); }
    };
  }
  if (mode === 'base') paging.replaceWith = () => { assert.equal(window.location.href, 'https://podcast.invalid/page/b'); swapped++; };
  const utf8 = mode.startsWith('utf8-');
  const superseded = mode === 'late-superseded';
  let staleReads = 0;
  let staleHeaders = 0;
  const deferred = mode !== 'oversize' && !utf8 && !pendingCancel;
  const retired = mode === 'fragment';
  const context = {window, document, URL, AbortController: superseded ? undefined : AbortController, TextDecoder,
    DOMParser: class {parseFromString(text) { parsed++; parsedText = text; return {getElementById: () => paging, querySelector: selector => selector.startsWith('meta') ? {content: mode === 'assets' ? 'other-v2' : 'fixture-v1'} : null}; }},
    fetch: (url, options) => {
      if (url.endsWith('/stall')) {
        secondSignal = options.signal;
        return new Promise(() => {});
      }
      signal = options.signal;
      if (superseded && url.endsWith('/page/c')) {
        return Promise.resolve(new Response('<div id="paging-area">C</div>', {headers: {'content-type': 'text/html'}}));
      }
      if (superseded) {
        return new Promise(resolve => {
          release = () => resolve({
            body: new ReadableStream({pull() { staleReads++; }, cancel}, {highWaterMark: 0}),
            get headers() { staleHeaders++; return new Headers({'content-type': 'text/html'}); }
          });
        });
      }
      if (deferred) return new Promise(resolve => { release = () => resolve(
        new Response('<div id="paging-area">B</div>', {headers: {'content-type': 'text/html'}})); });
      if (mode === 'pending-cancel-read-error') {
        return Promise.resolve({
          ok: true,
          headers: new Headers({'content-type': 'text/html'}),
          body: {getReader: () => ({
            read: () => Promise.reject(new Error('synthetic read failure')),
            cancel,
            releaseLock() { responseBody.locked = false; }
          })}
        });
      }
      let chunks = 0;
      const utf8Chunks = [new TextEncoder().encode('<div id="paging-area">Gr'), Uint8Array.of(0xc3)];
      if (mode !== 'utf8-truncated') {
        utf8Chunks.push(Uint8Array.of(mode === 'utf8-valid' ? 0xbc : 0x28), new TextEncoder().encode('ße</div>'));
      }
      const body = new ReadableStream({
        pull(controller) {
          if (utf8) {
            if (utf8Chunks.length) controller.enqueue(utf8Chunks.shift());
            else controller.close();
            return;
          }
          if (chunks++ === 4) controller.close();
          else controller.enqueue(new Uint8Array(1024 * 1024).fill(32));
        },
        cancel() { return pendingCancel ? cancel() : cancelled++; }
      });
      responseBody = body;
      const headers = {'content-type': 'text/html'};
      if (mode === 'pending-cancel-declared') headers['content-length'] = String(3 * 1024 * 1024);
      return Promise.resolve(new Response(body, {headers}));
    }};
  vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), context);
  const dispatch = (href, options = {}) => {
    const anchor = {tagName: 'A', attributes: [], href: new URL(href, window.location.href).href,
      getAttribute: key => key === 'href' ? href : null, hasAttribute: () => false,
      closest: () => options.owned ? {} : null};
    const event = {button: 0, ctrlKey: options.modified, target: {closest: () => anchor}, preventDefault() { this.defaultPrevented = true; }};
    click(event);
    return event;
  };
  if (mode === 'pending-cancel-read-error') responseBody = {locked: true};
  dispatch('/page/b');
  if (superseded) {
    dispatch('/page/c');
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(swapped, 1, 'the newer response must own the swap');
  }
  if (deferred) {
    if (['fragment', 'modified', 'owned'].includes(mode)) assert.equal(dispatch('#comments', {modified: mode === 'modified', owned: mode === 'owned'}).defaultPrevented, undefined);
    release();
  }
  // Drain promise and stream continuations, including fallback/cancellation.
  await new Promise(resolve => setTimeout(resolve, 100));
  if (superseded) {
    assert.equal(signal, undefined);
    assert.equal(cancelled, 1, 'the unused body must be cancelled without a transport abort');
    assert.equal(staleReads, 0);
    assert.equal(staleHeaders, 0);
    assert.equal(parsed, 1);
    assert.equal(parsedText, '<div id="paging-area">C</div>');
    assert.equal(swapped, 1);
    assert.equal(window.location.href, 'https://podcast.invalid/page/c');
    rejectCancel(new Error('synthetic stale cancellation failure'));
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(assigned, []);
    return;
  }
  if (pendingCancel) {
    assert.equal(cancelled, 1, 'refused body must be cancelled');
    assert.deepEqual(assigned, ['https://podcast.invalid/page/b'], 'fallback must run before cancellation settles');
    assert.equal(deadlines.size, 0, 'fallback must retire the deadline');
    assert.equal(signal.aborted, true);
    assert.equal(responseBody.locked, false);
    assert.equal(parsed, 0);
    rejectCancel(new Error('synthetic cancellation failure'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(assigned.length, 1, 'cleanup rejection must not trigger another fallback');
    return;
  }
  if (reentrant) {
    assert.equal(swapped, 1, 'the first swap must finish');
    assert.equal(secondSignal.aborted, false, 'the second request must still be in flight');
    assert.equal(deadlines.size, 1, 'the second navigation must keep its deadline');
    const [id, fire] = deadlines.entries().next().value;
    deadlines.delete(id);
    fire();
    assert.deepEqual(assigned, ['https://podcast.invalid/stall']);
    assert.equal(secondSignal.aborted, true);
    assert.equal(focused, 0, 'the retired swap must not move focus');
    return;
  }
  const admitted = (deferred && !retired) || mode === 'utf8-valid' ? 1 : 0;
  const fallback = !admitted && !retired || mode === 'assets';
  if (mode === 'utf8-valid') assert.equal(parsedText, '<div id="paging-area">Grüße</div>');
  assert.equal(parsed, admitted, 'unadmitted or retired HTML reached DOMParser');
  assert.equal(swapped, mode === 'assets' ? 0 : admitted);
  if (mode === 'cleanup') assert.equal(cancelled, 1, 'htmx owner was not retired');
  assert.equal(assigned.length, fallback ? 1 : 0);
  assert.equal(signal.aborted, fallback || retired);
  if (!deferred) {
    if (mode === 'oversize') assert.equal(cancelled, 1);
    assert.equal(responseBody.locked, false);
  }
}
main().catch(error => { console.error(error); process.exit(1); });

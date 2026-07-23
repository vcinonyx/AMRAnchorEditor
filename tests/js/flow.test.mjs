// flow.test.mjs — the whole browser side, driven headlessly against a real server.
//
// db.test.mjs proves the store; this proves the wiring. It loads the actual
// page into jsdom, runs the real ES modules against it, and lets their fetch
// calls reach a live `anchor-editor-web`. Nothing is mocked except the browser
// itself, so a broken element id, a missing export or a route that does not
// answer fails here rather than in front of a visitor.
//
// Needs a server:
//   python -c "from anchor_editor.web import create_web_app; \
//              create_web_app().run(port=5077)" &
//   node --test tests/js
//
// Skipped, not failed, when nothing is listening — the suite still runs offline.

import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';
import { JSDOM } from 'jsdom';

const BASE = process.env.ANCHOR_TEST_URL || 'http://127.0.0.1:5077';

// Captured before anything is installed onto the global: the page's fetch is
// replaced below, and a wrapper that called the global would call itself.
const netFetch = globalThis.fetch;

const alive = await netFetch(`${BASE}/healthz`).then(r => r.ok).catch(() => false);
const options = alive ? {} : { skip: `no server at ${BASE}` };

async function boot() {
  const html = await (await netFetch(BASE + '/')).text();
  const dom = new JSDOM(html, { url: BASE + '/', pretendToBeVisual: true });

  // Hand the modules a browser. Everything they touch is real except the
  // network, which is real too — it goes to the server under test.
  global.window = dom.window;
  global.document = dom.window.document;
  // node ships its own read-only `navigator`, so it has to be replaced rather
  // than assigned; the store reads navigator.storage through it.
  Object.defineProperty(global, 'navigator',
    { value: dom.window.navigator, configurable: true, writable: true });
  global.location = dom.window.location;
  // Blob and FormData stay node's own: they are what node's fetch understands,
  // and jsdom's separate implementations do not survive a multipart upload.
  global.confirm = () => true;
  dom.window.fetch = (url, init) =>
    netFetch(url.startsWith('http') ? url : BASE + url, init);
  global.fetch = dom.window.fetch;
  dom.window.indexedDB = global.indexedDB;
  dom.window.IDBKeyRange = global.IDBKeyRange;

  const web = await import('../../src/anchor_editor/static/js/web.js?' + Date.now());
  await settle();
  return { dom, web };
}

const settle = (ms = 400) => new Promise(r => setTimeout(r, ms));
const $ = id => document.getElementById(id);
const visible = id => !$(id).hidden;

test('the page boots into the library and lists the demo corpus', options, async () => {
  await boot();
  assert.ok(visible('view-library'), 'library view should be showing');
  assert.ok(!visible('view-editor'), 'editor should be hidden at boot');

  const demo = document.querySelector('#demo-list .card');
  assert.ok(demo, 'the demo corpus should be listed');
  assert.match(demo.textContent, /FraCaS/);
  assert.match(demo.textContent, /10 sentences/);

  // the source dropdown is filled from /api/config, not from markup
  assert.deepEqual([...$('prefill-source').options].map(o => o.value), ['levenshtein']);
});

test('opening the demo stores it and shows the first sentence', options, async () => {
  await boot();
  document.querySelector('#demo-list button[data-act="load"]').click();
  await settle(600);

  assert.ok(visible('view-editor'), 'should have navigated into the editor');
  assert.match(decodeURIComponent(location.hash), /^#edit\/demo:fracas$/);

  // the sentence list came out of IndexedDB, not out of the page
  assert.equal($('sent-select').options.length, 10);
  assert.match($('sentence').textContent, /\w/);
  assert.match($('sent-counter').textContent, /1 \/ 10/);

  // gold anchors shipped with the demo are in force
  const tokens = [...document.querySelectorAll('#tokens .token')];
  assert.ok(tokens.length > 0, 'token strip should be rendered');
  assert.ok(tokens.some(t => t.className.includes('assigned')),
            'the demo ships anchored sentences');
  assert.match($('progress-chip').textContent, /^\d+\/\d+ anchored$/);
});

test('clicking a node then a token anchors it, and it survives a reload',
     options, async () => {
  await boot();
  document.querySelector('#demo-list button[data-act="load"]').click();
  await settle(600);

  // The demo ships fully anchored, which makes the sharper test available:
  // move an anchor the gold data placed, and check the original survives
  // underneath it as the imported baseline.
  const state = (await import('../../src/anchor_editor/static/js/state.js')).state;
  const target = Object.entries(state.sentData.vars)
    .find(([, info]) => !info.excluded && info.anchor);
  assert.ok(target, 'the demo sentence should arrive with gold anchors');
  const [variable, info] = target;
  const was = info.anchor;
  const free = [...document.querySelectorAll('#tokens .token')]
    .find(t => t.dataset.tokId !== was);
  assert.ok(free, 'expected another token to move the anchor to');
  const tokenId = free.dataset.tokId;

  // the graph SVG is the click surface; drive the same handler it does
  const node = document.querySelector(`[data-amr-var="${variable}"]`);
  assert.ok(node, `the AMR graph should expose ${variable} as a clickable node`);
  node.dispatchEvent(new window.MouseEvent('click', { bubbles: true }));
  free.click();
  await settle(500);          // autosave is debounced

  assert.equal(state.sentData.vars[variable].anchor, tokenId);

  // reload from scratch: a new page, a new store handle, same data
  await boot();
  await settle(300);
  const db = await import('../../src/anchor_editor/static/js/db.js');
  const stored = await db.effectiveAnchors('demo:fracas', state.curSentId);
  assert.equal(stored[variable], tokenId,
               'the anchor should have been written to IndexedDB, not just the page');

  // and it counts as a change against the imported gold baseline
  const changes = await db.exportChanges('demo:fracas');
  assert.deepEqual(changes[state.curSentId], { [variable]: tokenId },
                   'moving a gold anchor should show up as a change against it');
  assert.notEqual(was, tokenId);
});

test('uploading a corpus reports what it built', options, async () => {
  const { dom } = await boot();
  location.hash = '#new';
  await settle(200);
  assert.ok(visible('view-new'));

  const amr = '# ::id u1\n# ::snt The dog runs.\n(r / run-01 :ARG0 (d / dog))\n';
  const conllu = '# sent_id = u1\n# text = The dog runs.\n'
    + '1\tThe\tthe\tDET\tDT\t_\t2\tdet\t_\t_\n'
    + '2\tdog\tdog\tNOUN\tNN\t_\t3\tnsubj\t_\t_\n'
    + '3\truns\trun\tVERB\tVBZ\t_\t0\troot\t_\t_\n';

  // jsdom cannot synthesise a file picker, so hand the wizard its files the
  // way the picker would.
  const put = (id, name, text) => {
    const file = new dom.window.File([text], name, { type: 'text/plain' });
    Object.defineProperty($(id), 'files', { value: [file], configurable: true });
    $(id).dispatchEvent(new dom.window.Event('change'));
  };
  put('file-amr', 'u.amr.txt', amr);
  put('file-conllu', 'u.conllu', conllu);
  await settle(200);

  assert.match($('report-amr').textContent, /1 AMR sentence/);
  assert.match($('report-conllu').textContent, /1 parsed sentence/);
  assert.equal($('create-btn').disabled, false);

  $('create-btn').click();
  await settle(1200);

  assert.ok(visible('view-editor'),
            'a created corpus should open in the editor; wizard said: '
            + `${$('create-status').textContent} / ${$('diagnostics').textContent}`);
  assert.equal($('sent-select').options.length, 1);
  assert.match($('sentence').textContent, /The dog runs\./);
});

test('a mismatched CoNLL-U is refused with an explanation', options, async () => {
  const { dom } = await boot();
  location.hash = '#new';
  await settle(200);

  const put = (id, name, text) => {
    const file = new dom.window.File([text], name, { type: 'text/plain' });
    Object.defineProperty($(id), 'files', { value: [file], configurable: true });
    $(id).dispatchEvent(new dom.window.Event('change'));
  };
  put('file-amr', 'u.amr.txt', '# ::id a1\n# ::snt Hi.\n(h / hi)\n');
  put('file-conllu', 'u.conllu',
      '# sent_id = zzz9\n# text = Hi.\n1\tHi\thi\tINTJ\tUH\t_\t0\troot\t_\t_\n');
  await settle(200);
  $('create-btn').click();
  await settle(600);

  assert.ok(visible('view-new'), 'should stay on the wizard');
  const text = $('diagnostics').textContent;
  assert.match(text, /none of the 1 AMR ids appear in the CoNLL-U/);
  assert.match(text, /'a1'/);
  assert.match(text, /'zzz9'/);
});

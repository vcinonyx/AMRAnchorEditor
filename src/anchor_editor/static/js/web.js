// web.js — the entry point for the browser-storage mode.
//
// Three views in one page (library, new corpus, editor), switched on the URL
// hash so the back button works and a corpus can be linked to. The editor
// itself is the same module the local CLI page loads; this file only decides
// which corpus it should be showing.

import { state, el } from './state.js';
import * as db from './db.js';
import * as prefill from './prefill.js';
import * as exporter from './export.js';
import { openCorpus } from './main.js';
import * as library from './views/library.js';
import * as wizard from './views/wizard.js';

const VIEWS = ['view-library', 'view-new', 'view-editor'];

function show(id) {
  VIEWS.forEach(name => { el(name).hidden = (name !== id); });
}

function notify(message) {
  const line = el('storage-line');
  if (line) line.textContent = message;
}

// ── routing ─────────────────────────────────────────────────────────────

function goto(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

async function route() {
  const hash = location.hash || '#library';

  if (hash.startsWith('#edit/')) {
    const corpusId = decodeURIComponent(hash.slice('#edit/'.length));
    const corpus = await db.getCorpus(corpusId);
    if (!corpus) return goto('#library');       // deleted, or a stale link
    show('view-editor');
    await db.touchCorpus(corpusId);
    await openCorpus({ corpusId, sentIds: corpus.sentIds || [], name: corpus.name });
    return updateProgress();
  }

  if (hash === '#new') {
    show('view-new');
    return;
  }

  show('view-library');
  await library.render();
  return storageLine();
}

// ── the editor's corpus-level extras ────────────────────────────────────

async function updateProgress() {
  const chip = el('progress-chip');
  if (!chip || !state.corpusId) return;
  const p = await db.progress(state.corpusId);
  chip.textContent = `${p.anchored}/${p.anchorable} anchored`;
}

/**
 * What the browser is holding, and whether it will keep it. Worth saying out
 * loud: this is the only copy, and a browser may evict it under pressure
 * unless it has been asked not to.
 */
async function storageLine() {
  const line = el('storage-line');
  if (!line) return;
  const estimate = await db.storageEstimate();
  const corpora = await db.listCorpora();
  const used = estimate && estimate.usage
    ? `${(estimate.usage / 1048576).toFixed(1)} MB` : 'some space';
  line.textContent = `${corpora.length} corpus/corpora in this browser, using ${used}. `
    + 'Everything here is stored only on this machine — export anything you want to keep.';

  const warn = el('storage-warn');
  if (!warn) return;
  const persisted = navigator.storage && navigator.storage.persisted
    ? await navigator.storage.persisted().catch(() => false) : false;
  if (!persisted && corpora.length) {
    warn.hidden = false;
    warn.textContent = 'This browser has not promised to keep the data — '
      + 'it may be evicted if the disk fills up.';
  } else {
    warn.hidden = true;
  }
}

// ── boot ────────────────────────────────────────────────────────────────

(async function boot() {
  document.body.addEventListener('click', event => {
    const target = event.target.closest('[data-goto]');
    if (target) { event.preventDefault(); goto(target.dataset.goto); }
    const exp = event.target.closest('[data-export]');
    if (exp) {
      event.preventDefault();
      const kind = exp.dataset.export;
      const done = kind === 'corpus'
        ? exporter.exportCorpus(state.corpusId)
        : exporter.exportAnchors(state.corpusId, kind);
      done.catch(error => notify(error.message || String(error)));
    }
  });

  el('new-corpus-btn').addEventListener('click', () => { wizard.reset(); goto('#new'); });
  library.init({ onOpen: id => goto(`#edit/${encodeURIComponent(id)}`), onNotify: notify });
  wizard.init({ onOpen: id => goto(`#edit/${encodeURIComponent(id)}`) });

  // Keep the corpus-level counter honest as anchors are placed.
  el('view-editor').addEventListener('click', () => setTimeout(updateProgress, 400));

  window.addEventListener('hashchange', route);

  try {
    const config = await (await fetch('/api/config')).json();
    prefill.setSources(config.prefill_sources);
    await library.renderDemos(config.demos);
  } catch (_) {
    await library.renderDemos([]);
  }

  // Ask once, up front: the answer matters most before there is work to lose.
  db.requestPersistence();
  await route();
})();

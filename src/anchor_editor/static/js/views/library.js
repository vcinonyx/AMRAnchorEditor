// views/library.js — what you have, and how to open it.
//
// The landing view. It exists because the browser is now the corpus store:
// there is no folder to point the tool at, so the tool has to be able to show
// you what it is holding, how far through each corpus you are, and how to get
// any of it back out.

import { el, esc } from '../state.js';
import * as db from '../db.js';
import * as exporter from '../export.js';

let _open = () => {};          // installed by web.js: navigate to the editor
let _notify = () => {};

export function init({ onOpen, onNotify }) {
  _open = onOpen;
  _notify = onNotify || (() => {});
  el('corpus-list').addEventListener('click', onCardClick);
  el('demo-list').addEventListener('click', onDemoClick);
}

// ── your corpora ────────────────────────────────────────────────────────

export async function render() {
  const list = el('corpus-list');
  const corpora = await db.listCorpora();
  if (!corpora.length) {
    list.innerHTML = '<p class="empty">No corpora yet. Add one, or open the '
      + 'example below.</p>';
    return;
  }
  const rows = await Promise.all(corpora.map(async corpus => {
    const p = await db.progress(corpus.id);
    return { corpus, p };
  }));
  list.innerHTML = rows.map(({ corpus, p }) => card(corpus, p)).join('');
}

function card(corpus, p) {
  const pct = p.anchorable ? Math.round(100 * p.anchored / p.anchorable) : 0;
  return `
  <article class="card" data-id="${esc(corpus.id)}">
    <h3>${esc(corpus.name)}</h3>
    <p class="card-meta">
      ${p.sentences} sentences · ${p.anchored}/${p.anchorable} anchored
      ${corpus.source === 'demo' ? '· <span class="tag">example</span>' : ''}
    </p>
    <div class="bar"><span style="width:${pct}%"></span></div>
    <p class="card-when">opened ${esc(when(corpus.openedAt))}</p>
    <div class="card-actions">
      <button class="primary" data-act="open">Open</button>
      <button data-act="export">Export anchors</button>
      <button data-act="backup">Backup</button>
      <button class="danger" data-act="delete">Delete</button>
    </div>
  </article>`;
}

function when(iso) {
  if (!iso) return 'never';
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} d ago`;
}

async function onCardClick(event) {
  const button = event.target.closest('button[data-act]');
  if (!button) return;
  const id = button.closest('.card').dataset.id;
  const act = button.dataset.act;

  if (act === 'open') return _open(id);
  if (act === 'export') {
    const n = await exporter.exportAnchors(id, 'merged');
    return _notify(`exported anchors for ${n} sentence(s)`);
  }
  if (act === 'backup') {
    const n = await exporter.exportCorpus(id);
    return _notify(`backed up ${n} sentence(s)`);
  }
  if (act === 'delete') {
    const corpus = await db.getCorpus(id);
    const p = await db.progress(id);
    // Deleting is the one irreversible thing in the tool: there is no copy
    // anywhere else, so say what is about to be lost rather than "are you sure".
    const ok = confirm(`Delete "${corpus.name}"?\n\n${p.sentences} sentences and `
      + `${p.anchored} anchors will be gone from this browser. Nothing is stored `
      + `on the server, so this cannot be undone — export first if you need them.`);
    if (!ok) return;
    await db.deleteCorpus(id);
    _notify('corpus deleted');
    return render();
  }
}

// ── example corpora ─────────────────────────────────────────────────────

export async function renderDemos(demos) {
  const list = el('demo-list');
  if (!demos || !demos.length) {
    list.innerHTML = '<p class="empty">No example corpora are installed.</p>';
    return;
  }
  list.innerHTML = demos.map(demo => `
    <article class="card demo" data-key="${esc(demo.key)}">
      <h3>${esc(demo.name)}</h3>
      <p class="card-meta">${demo.sentences} sentences</p>
      <p class="card-desc">${esc(demo.description || '')}</p>
      <div class="card-actions">
        <button class="primary" data-act="load">Open example</button>
      </div>
    </article>`).join('');
}

async function onDemoClick(event) {
  const button = event.target.closest('button[data-act="load"]');
  if (!button) return;
  const key = button.closest('.card').dataset.key;
  button.disabled = true;
  button.textContent = 'Loading…';
  try {
    const id = await loadDemo(key);
    _open(id);
  } catch (error) {
    _notify(error.message || String(error));
    button.disabled = false;
    button.textContent = 'Open example';
  }
}

/** Copy a shipped corpus into this browser, so it can be edited like any other. */
export async function loadDemo(key) {
  const res = await fetch(`/api/demo/${encodeURIComponent(key)}`);
  if (!res.ok) throw new Error(`could not load the example corpus (${res.status})`);
  const bundle = await res.json();
  return importBundle(bundle, { source: 'demo', id: `demo:${key}` });
}

/**
 * Store a corpus bundle — a demo, or a backup being restored. Anchors that
 * come with it are the imported baseline, never the working set: opening an
 * example and changing it must still leave the original recoverable.
 */
export async function importBundle(bundle, { source = 'upload', id = null } = {}) {
  if (!bundle || !Array.isArray(bundle.sentences) || !bundle.sentences.length) {
    throw new Error('That file is not an Anchor Editor corpus bundle.');
  }
  const corpusId = id || `c-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  await db.putCorpus({
    id: corpusId,
    name: bundle.name || 'corpus',
    source,
    counts: bundle.counts || { sentences: bundle.sentences.length },
    diagnostics: bundle.diagnostics || [],
  }, bundle.sentences);
  if (bundle.anchors && Object.keys(bundle.anchors).length) {
    await db.importAnchors(corpusId, bundle.anchors);
  }
  return corpusId;
}

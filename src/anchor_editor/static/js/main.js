// main.js — bootstrap and orchestration: navigation, sentence rendering,
// click-to-connect editing, save.

import { state, el, esc } from './state.js';
import * as api from './api.js';
import * as graph from './graph.js';
import * as overlay from './overlay.js';
import * as prefill from './prefill.js';

// ── click-to-connect ────────────────────────────────────────────────────
//
// Link by clicking one endpoint then the other, in either order:
//   click an AMR node, then a UD token  -> anchor created
//   click a UD token, then an AMR node  -> anchor created
// Clicking the already-pending endpoint again clears it. Re-linking an
// anchored pair toggles the anchor off.

function connectAnchor(v, uid) {
  const info = state.sentData.vars[v];
  if (!info || isExcluded(info)) return;
  const toggleOff = (info.anchor === uid);
  info.anchor = toggleOff ? null : uid;
  const tok = (!toggleOff && uid) ? state.sentData.ud_tokens[uid] : null;
  info.anchor_form = tok ? tok.form : null;
  state.dirty[state.curSentId] = state.dirty[state.curSentId] || {};
  state.dirty[state.curSentId][v] = info.anchor;
  autosave();
}

// In file mode the server holds the corpus, so an unsaved tab loses only what
// was not sent. In local mode nothing else holds it: an edit that is not
// written to IndexedDB is simply gone. So local mode writes every edit, and
// the Save button becomes a formality.
let autosaveTimer = null;
function autosave() {
  if (api.MODE !== 'local') return;
  clearTimeout(autosaveTimer);
  autosaveTimer = setTimeout(() => saveAll({ quiet: true }), 250);
}

// Click an AMR node: link it to the sticky pending token (which stays
// selected so several nodes can share one token), else make it pending.
function pickVar(v) {
  const info = state.sentData.vars[v];
  if (info && isExcluded(info)) return;
  if (state.pendingTok != null) {
    connectAnchor(v, state.pendingTok);   // pendingTok stays sticky
    refresh();
    return;
  }
  state.selectedVar = (state.selectedVar === v) ? null : v;
  refresh();
}

// Click a UD token: assign it to a waiting var, else make it sticky-pending.
function pickToken(uid) {
  if (state.selectedVar != null) {
    connectAnchor(state.selectedVar, uid);
    state.selectedVar = null;             // one var -> one token: done
    refresh();
    return;
  }
  state.pendingTok = (state.pendingTok === uid) ? null : uid;
  refresh();
}

function clearAnchor(sid, v) {
  state.sentData.vars[v].anchor = null;
  state.sentData.vars[v].anchor_form = null;
  state.dirty[sid] = state.dirty[sid] || {};
  state.dirty[sid][v] = null;
  if (state.selectedVar === v) state.selectedVar = null;
  refresh();
}

function refresh() {
  renderTokens();
  graph.highlightGraphs();
}

// ── exclusion (client-side overrides) ───────────────────────────────────

function isExcluded(info) {
  if (!info.excluded) return false;
  if (el('editExcluded').checked) return false;
  const allow91 = el('allow91').checked;
  if (allow91 && info.concept && info.concept.endsWith('-91')) return false;
  return true;
}

// ── rendering ───────────────────────────────────────────────────────────

function render() {
  el('sentence').textContent = state.sentData.sentence;
  el('penman-code').innerHTML = state.sentData.penman
    ? overlay.penmanHighlight(state.sentData.penman)
    : '<span style="color:#64748b">(no penman)</span>';
  renderTokens();
}

function renderTokens() {
  const container = el('tokens');
  container.innerHTML = '';

  const tokVars = {};
  for (const [v, info] of Object.entries(state.sentData.vars)) {
    if (info.anchor) (tokVars[info.anchor] = tokVars[info.anchor] || []).push(v);
  }

  for (const [uid, tok] of Object.entries(state.sentData.ud_tokens)) {
    const assigned = uid in tokVars;
    const isTarget = assigned && state.selectedVar
      && tokVars[uid].includes(state.selectedVar);
    const div = document.createElement('div');
    div.className = 'token'
      + (assigned ? ' assigned' : '')
      + (isTarget ? ' sel-target' : '')
      + (uid === state.pendingTok ? ' pending' : '');
    div.dataset.tokId = uid;
    div.innerHTML =
      `<span class="tok-form">${esc(tok.form)}</span>` +
      `<span class="tok-id">${esc(uid)}</span>` +
      `<span class="tok-upos">${esc(tok.upos)}</span>` +
      (tokVars[uid] ? `<span class="tok-vars">${esc(tokVars[uid].join(', '))}</span>` : '');
    div.onclick = () => pickToken(uid);
    container.appendChild(div);
  }
}

// ── navigation ──────────────────────────────────────────────────────────

function navigate(dir) {
  state.curIdx = Math.max(0, Math.min(state.sentIds.length - 1, state.curIdx + dir));
  loadSentence(state.sentIds[state.curIdx]);
}

async function loadSentence(sid) {
  state.curIdx = state.sentIds.indexOf(sid);
  state.curSentId = sid;
  state.selectedVar = null;
  state.pendingTok = null;
  prefill.clear();

  el('sent-select').value = sid;
  el('sent-counter').textContent = (state.curIdx + 1) + ' / ' + state.sentIds.length;
  el('btn-prev').disabled = (state.curIdx === 0);
  el('btn-next').disabled = (state.curIdx === state.sentIds.length - 1);

  el('amr-content').innerHTML = '<div class="graph-loading">Rendering…</div>';
  el('ud-content').innerHTML = '<div class="graph-loading">Rendering…</div>';

  state.sentData = await api.getSentence(sid);

  // Overlay unsaved dirty state
  if (state.dirty[sid]) {
    for (const [v, uid] of Object.entries(state.dirty[sid])) {
      if (state.sentData.vars[v]) {
        state.sentData.vars[v].anchor = uid;
        const tok = uid ? state.sentData.ud_tokens[uid] : null;
        state.sentData.vars[v].anchor_form = tok ? tok.form : null;
      }
    }
  }

  render();
  graph.loadGraphs(sid);   // slow path (graphviz) — fire and forget
}

// ── save ────────────────────────────────────────────────────────────────

async function saveAll({ quiet = false } = {}) {
  const btn = el('save-btn');
  const st = el('save-status');
  if (!quiet) btn.disabled = true;

  if (Object.keys(state.dirty).length === 0) {
    if (!quiet) {
      st.textContent = 'No changes.';
      btn.disabled = false;
      setTimeout(() => { st.textContent = ''; }, 1500);
    }
    return;
  }
  if (!quiet) st.textContent = 'Saving…';
  const patch = state.dirty;
  state.dirty = {};                    // claim the patch before the await
  try {
    const data = await api.save(patch);
    st.textContent = data.ok ? 'Saved ✓' : 'Error!';
    if (!data.ok) Object.assign(state.dirty, patch);
  } catch (e) {
    // Put the edits back so the next save retries them rather than losing them.
    Object.assign(state.dirty, patch);
    st.textContent = e.message || 'Error!';
  }
  if (!quiet) btn.disabled = false;
  setTimeout(() => { st.textContent = ''; }, quiet ? 1200 : 2000);
}

async function copyDict() {
  const btn = el('copy-btn');
  if (!state.sentData) return;
  const mapping = {};
  for (const [v, info] of Object.entries(state.sentData.vars)) {
    if (info.anchor) mapping[v] = info.anchor;
  }
  try {
    await navigator.clipboard.writeText(JSON.stringify(mapping, null, 2));
    btn.textContent = 'Copied ✓';
  } catch (e) {
    btn.textContent = 'Error!';
  }
  setTimeout(() => { btn.textContent = 'Copy Dict'; }, 2000);
}

// ── init ────────────────────────────────────────────────────────────────

// Load a corpus into the editor. File mode calls this once with the ids the
// page was rendered with; local mode calls it whenever the library opens a
// corpus, so it must be safe to call more than once.
export async function openCorpus({ corpusId = null, sentIds = [], name = '' } = {}) {
  state.corpusId = corpusId;
  state.corpusName = name || state.corpusName;
  state.sentIds = sentIds;
  state.dirty = {};
  state.graphsCache = {};

  const sel = el('sent-select');
  sel.innerHTML = '';
  sentIds.forEach(id => {
    const opt = document.createElement('option');
    opt.value = id; opt.textContent = id;
    sel.appendChild(opt);
  });
  const label = el('dataset-label');
  if (label && state.corpusName) label.textContent = state.corpusName;
  if (sentIds.length) await loadSentence(sentIds[0]);
}

function installHandlers() {
  overlay.setPickVar(pickVar);
  graph.setPickHandlers(pickVar, pickToken);
  prefill.init(connectAnchor, refresh);

  const sel = el('sent-select');
  sel.addEventListener('change', () => loadSentence(sel.value));
  el('btn-prev').addEventListener('click', () => navigate(-1));
  el('btn-next').addEventListener('click', () => navigate(+1));
  el('save-btn').addEventListener('click', saveAll);
  el('copy-btn').addEventListener('click', copyDict);
  el('allow91').addEventListener('change', refresh);
  el('editExcluded').addEventListener('change', refresh);
  el('showLinks').addEventListener('change', overlay.drawLinks);
  el('showLabels').addEventListener('change', overlay.drawLinks);
  el('amr-zoom-out').addEventListener('click', () => graph.zoomAmr(1 / 1.15));
  el('amr-zoom-in').addEventListener('click', () => graph.zoomAmr(1.15));
  el('amr-zoom-lvl').addEventListener('click', graph.zoomAmrReset);

  // Keep link lines aligned on scroll / resize / layout toggles.
  const amrContent = el('amr-content');
  amrContent.addEventListener('scroll', overlay.drawLinks, { passive: true });
  window.addEventListener('resize', overlay.drawLinks);
  amrContent.addEventListener('wheel', e => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    graph.zoomAmr(e.deltaY < 0 ? 1.1 : 1 / 1.1);
  }, { passive: false });
  el('penman-details')
    .addEventListener('toggle', () => requestAnimationFrame(overlay.drawLinks));

  document.addEventListener('keydown', e => {
    if (e.target.tagName === 'SELECT' || e.target.tagName === 'INPUT') return;
    if (e.key === 'ArrowLeft') navigate(-1);
    if (e.key === 'ArrowRight') navigate(+1);
    if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); saveAll(); }
    if (e.key === 'Escape') {
      state.selectedVar = null;
      state.pendingTok = null;
      refresh();
    }
  });
}

installHandlers();

// File mode arrives with its corpus already chosen and rendered into the page.
// Local mode waits: the library decides which corpus to open.
if (api.MODE === 'file') {
  openCorpus({ sentIds: state.sentIds, name: state.corpusName });
}

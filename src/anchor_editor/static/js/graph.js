// graph.js — SVG injection, node click delegation, zoom, and graph
// highlighting. Clicks are bound off the data-amr-var / data-ud-id
// attributes the server injects into each graph (see render.py).

import { state, el } from './state.js';
import { byAmrVar, byUdId, drawLinks } from './overlay.js';
import * as api from './api.js';

// main.js installs the pick handlers (avoids a circular import).
let _pickVar = () => {};
let _pickToken = () => {};
export function setPickHandlers(pickVar, pickToken) {
  _pickVar = pickVar;
  _pickToken = pickToken;
}

export async function loadGraphs(sid) {
  if (state.graphsCache[sid]) {
    if (state.curSentId === sid) showGraphs(state.graphsCache[sid]);
    return;
  }
  try {
    const data = await api.getGraphs(sid);
    state.graphsCache[sid] = data;
    if (state.curSentId === sid) showGraphs(data);
  } catch (e) {
    if (state.curSentId !== sid) return;
    ['amr-content', 'ud-content'].forEach(id => {
      el(id).innerHTML =
        '<div class="graph-loading" style="color:#dc2626">Failed to load graph</div>';
    });
  }
}

export function showGraphs(data) {
  el('amr-content').innerHTML =
    data.amr_svg || '<div class="graph-loading">No AMR graph</div>';
  el('ud-content').innerHTML =
    data.ud_svg || '<div class="graph-loading">No UD graph</div>';
  setupGraphInteractivity();
  applyAmrZoom();
  highlightGraphs();
}

function setupGraphInteractivity() {
  // AMR nodes -> click to pick / link the variable.
  document.querySelectorAll('[data-amr-var]').forEach(g => {
    const v = g.getAttribute('data-amr-var');
    if (!state.sentData || !state.sentData.vars[v]) return;
    g.style.cursor = 'pointer';
    g.addEventListener('click', e => { e.stopPropagation(); _pickVar(v); });
  });

  // UD graph nodes (if any) -> same as clicking the token box.
  document.querySelectorAll('[data-ud-id]').forEach(g => {
    const uid = g.getAttribute('data-ud-id');
    g.addEventListener('click', e => { e.stopPropagation(); _pickToken(uid); });
  });
}

// ── zoom ────────────────────────────────────────────────────────────────

export function applyAmrZoom() {
  const svg = document.querySelector('#amr-content svg');
  if (!svg) return;
  let vb = svg.getAttribute('viewBox');
  if (!vb) {
    const w = parseFloat(svg.getAttribute('width'))  || svg.getBoundingClientRect().width;
    const h = parseFloat(svg.getAttribute('height')) || svg.getBoundingClientRect().height;
    vb = `0 0 ${w} ${h}`;
    svg.setAttribute('viewBox', vb);
  }
  const [, , vbW, vbH] = vb.split(/\s+/).map(Number);
  svg.style.width  = (vbW * state.amrZoom) + 'px';
  svg.style.height = (vbH * state.amrZoom) + 'px';
  const lbl = el('amr-zoom-lvl');
  if (lbl) lbl.textContent = Math.round(state.amrZoom * 100) + '%';
  drawLinks();
}

export function zoomAmr(factor) {
  state.amrZoom = Math.min(3, Math.max(0.3, state.amrZoom * factor));
  applyAmrZoom();
}

export function zoomAmrReset() {
  state.amrZoom = 0.85;
  applyAmrZoom();
}

// ── highlighting ────────────────────────────────────────────────────────

export function highlightGraphs() {
  document.querySelectorAll('[data-amr-var]').forEach(g =>
    g.classList.remove('amr-selected', 'amr-anchored'));
  document.querySelectorAll('[data-ud-id]').forEach(g =>
    g.classList.remove('ud-assigned', 'ud-sel-target'));

  if (!state.sentData) { drawLinks(); return; }

  for (const [v, info] of Object.entries(state.sentData.vars)) {
    if (!info.anchor) continue;
    byAmrVar(v).forEach(g => g.classList.add('amr-anchored'));
    byUdId(info.anchor).forEach(g => g.classList.add('ud-assigned'));
  }

  if (state.selectedVar) {
    byAmrVar(state.selectedVar).forEach(g => g.classList.add('amr-selected'));
    const info = state.sentData.vars[state.selectedVar];
    if (info && info.anchor) {
      byUdId(info.anchor).forEach(g => {
        g.classList.remove('ud-assigned');
        g.classList.add('ud-sel-target');
      });
    }
  }

  drawLinks();
}

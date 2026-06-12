// overlay.js — anchor link overlay (UD token box <-> AMR graph node) and
// penman syntax highlighting.
//
// For every anchor draw a curved connector from the token box in the strip
// to the border of its AMR node — dashed per-token colour by default, solid
// amber (with a label) for the selected variable. Positions are read live
// from the DOM, so links track scrolling / layout changes.

import { state, el } from './state.js';

const SVG_NS = 'http://www.w3.org/2000/svg';

// Line clicks select the var — main.js installs its pickVar here to avoid
// a circular import.
let _pickVar = () => {};
export function setPickVar(fn) { _pickVar = fn; }

function _cssEsc(s) {
  return (window.CSS && CSS.escape) ? CSS.escape(String(s)) : String(s);
}

export function byAmrVar(v) {
  return [...document.querySelectorAll('[data-amr-var]')]
    .filter(g => g.getAttribute('data-amr-var') === v);
}

export function byUdId(uid) {
  return [...document.querySelectorAll('[data-ud-id]')]
    .filter(g => g.getAttribute('data-ud-id') === uid);
}

function _line(layer, p1, p2, opts) {
  const dy = Math.max(24, Math.abs(p2.y - p1.y) / 2);
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('d', `M ${p1.x} ${p1.y} C ${p1.x} ${p1.y + dy}, ${p2.x} ${p2.y - dy}, ${p2.x} ${p2.y}`);
  path.setAttribute('fill', 'none');
  path.setAttribute('stroke', opts.stroke);
  path.setAttribute('stroke-width', opts.width);
  path.setAttribute('stroke-opacity', opts.opacity);
  path.setAttribute('stroke-linecap', 'round');
  if (opts.dash) path.setAttribute('stroke-dasharray', opts.dash);
  if (opts.onClick) path.addEventListener('click', opts.onClick);
  layer.appendChild(path);
}

// Token strip is below the AMR graph, so links attach to the token's TOP-centre.
function _tokenTopPt(tokEl, host) {
  const t = tokEl.getBoundingClientRect();
  return { x: t.left - host.left + t.width / 2, y: t.top - host.top,
           vx: t.left + t.width / 2, vy: t.top };
}

// Point on the AMR node's ellipse border facing (towardVx, towardVy), clamped
// vertically to the AMR viewport so a scrolled-away node points to the panel edge.
function _amrAnchorPt(g, host, clip, towardVx, towardVy) {
  const shape = g.querySelector('ellipse, polygon, path, text') || g;
  const r = shape.getBoundingClientRect();
  if (r.width === 0 && r.height === 0) return null;
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  const rx = r.width / 2, ry = r.height / 2;
  const dx = towardVx - cx, dy = towardVy - cy;
  const norm = Math.sqrt((dx * dx) / (rx * rx) + (dy * dy) / (ry * ry)) || 1;
  const by = cy + dy / norm;
  const clampedY = Math.max(clip.top, Math.min(clip.bottom, by));
  return { x: (cx + dx / norm) - host.left, y: clampedY - host.top, atEdge: clampedY !== by };
}

// Colour links by target UD token: links to the same token share a colour
// (dual anchoring is visible at a glance). Palette cycles by token order.
const LINK_PALETTE = ['#2563eb', '#dc2626', '#059669', '#7c3aed', '#d97706',
                      '#0891b2', '#db2777', '#65a30d', '#4f46e5', '#ea580c',
                      '#0d9488', '#9333ea'];

export function drawLinks() {
  const layer = el('link-layer');
  if (!layer) return;
  const host = el('work-area').getBoundingClientRect();
  layer.setAttribute('width', host.width);
  layer.setAttribute('height', host.height);
  layer.setAttribute('viewBox', `0 0 ${host.width} ${host.height}`);
  layer.innerHTML = '';
  if (!state.sentData) return;

  const clip = el('amr-content').getBoundingClientRect();
  if (!el('showLinks').checked) return;
  const showLabels = el('showLabels').checked;

  // Selected var last so its line sits on top.
  const anchored = Object.entries(state.sentData.vars)
    .filter(([, info]) => info.anchor)
    .sort(([a], [b]) => (a === state.selectedVar ? 1 : 0) - (b === state.selectedVar ? 1 : 0));

  const tokIds = [...new Set(anchored.map(([, info]) => info.anchor))]
    .sort((a, b) => Number(a) - Number(b));
  const tokColor = new Map(tokIds.map((t, i) => [t, LINK_PALETTE[i % LINK_PALETTE.length]]));

  for (const [v, info] of anchored) {
    const tokEl = document.querySelector('.token[data-tok-id="' + _cssEsc(info.anchor) + '"]');
    const amrEl = byAmrVar(v)[0];
    if (!tokEl || !amrEl) continue;
    const tokPt  = _tokenTopPt(tokEl, host);                              // token top (below)
    const nodePt = _amrAnchorPt(amrEl, host, clip, tokPt.vx, tokPt.vy);   // node border (above)
    if (!nodePt) continue;
    const sel = (v === state.selectedVar);
    const col = sel ? '#f59e0b' : (tokColor.get(info.anchor) || '#94a3b8');
    _line(layer, nodePt, tokPt, {
      stroke:  col,
      width:   sel ? 2.6 : 1.4,
      opacity: sel ? 0.98 : 0.75,
      dash:    sel ? null : '5 4',
      onClick: () => _pickVar(v),
    });
    if (!nodePt.atEdge) {
      const dot = document.createElementNS(SVG_NS, 'circle');
      dot.setAttribute('cx', nodePt.x); dot.setAttribute('cy', nodePt.y);
      dot.setAttribute('r', sel ? 4 : 2.6);
      dot.setAttribute('fill', col);
      layer.appendChild(dot);
    }
    if (sel || showLabels) {  // label the edge "form - concept"
      const lbl = document.createElementNS(SVG_NS, 'text');
      lbl.setAttribute('x', (nodePt.x + tokPt.x) / 2 + 6);
      lbl.setAttribute('y', (nodePt.y + tokPt.y) / 2 - 3);
      lbl.setAttribute('fill', sel ? '#b45309' : '#64748b');
      lbl.setAttribute('font-size', sel ? '11' : '10');
      lbl.setAttribute('font-family', 'monospace');
      lbl.textContent = `${info.anchor_form || ''} - ${info.concept || ''}`;
      layer.appendChild(lbl);
    }
  }
}

export function penmanHighlight(text) {
  let s = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  // quoted strings first (before role matching eats colons)
  s = s.replace(/"[^"]*"/g, m => `<span class="pm-str">${m}</span>`);
  // roles
  s = s.replace(/:[a-zA-Z0-9_-]+/g, m => `<span class="pm-role">${m}</span>`);
  // var / concept
  s = s.replace(/\b([a-z]\d*)\s+(\/)\s+(\S+)/g,
    (_, v, sl, c) =>
      `<span class="pm-var">${v}</span> <span class="pm-slash">${sl}</span> <span class="pm-concept">${c}</span>`);
  return s;
}

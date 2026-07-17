// state.js — shared editor state + a tiny event bus.
//
// Every module reads and writes this single object rather than its own
// globals, so "what is selected right now" has exactly one answer.

export const state = {
  // In file mode the page arrives knowing its corpus; in local mode the
  // library sets these once the visitor picks one.
  corpusId: null,
  corpusName: (window.__EDITOR__ && window.__EDITOR__.dataset) || '',
  sentIds: (window.__EDITOR__ && window.__EDITOR__.sentIds) || [],
  curIdx: 0,
  curSentId: null,
  sentData: null,      // /sentence payload for the current sentence
  selectedVar: null,   // pending AMR variable (click one endpoint, then the other)
  pendingTok: null,    // pending (sticky) UD token id
  dirty: {},           // {sid: {var: uid|null}} — unsaved merge-patch
  graphsCache: {},     // {sid: {amr_svg, ud_svg}}
  amrZoom: 0.85,
};

const listeners = {};

export function on(event, fn) {
  (listeners[event] = listeners[event] || []).push(fn);
}

export function emit(event, detail) {
  for (const fn of listeners[event] || []) fn(detail);
}

export function el(id) {
  return document.getElementById(id);
}

export function esc(s) {
  if (s == null) return '';
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
                  .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

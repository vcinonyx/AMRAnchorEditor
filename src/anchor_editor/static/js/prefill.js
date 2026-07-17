// prefill.js — pre-filling proposals panel.
//
// Flow: pick a source -> "Suggest" fetches proposals for the current
// sentence (the server filters them to unanchored, non-excluded
// variables) -> each proposal renders as a chip with an Accept button; Accept
// routes through the SAME connectAnchor path as a manual click, so
// accepted anchors are dirty-tracked and saved like hand edits.

import { state, el, esc } from './state.js';
import * as api from './api.js';

let _accept = () => {};        // main.js installs connectAnchor-based acceptor
let _rerender = () => {};
export function init(acceptFn, rerenderFn) {
  _accept = acceptFn;
  _rerender = rerenderFn;
  el('prefill-btn').addEventListener('click', suggest);
  el('prefill-accept-all').addEventListener('click', acceptAll);
  setSources((window.__EDITOR__ && window.__EDITOR__.prefillSources) || null);
}

/** Fill the source dropdown. The server is the authority on what exists. */
export function setSources(list) {
  const sel = el('prefill-source');
  sel.innerHTML = '';
  for (const name of (list && list.length ? list : ['levenshtein'])) {
    const opt = document.createElement('option');
    opt.value = name; opt.textContent = name;
    sel.appendChild(opt);
  }
}

let proposals = {};   // {var: {token_id, form, conflict}} for the current sentence

export function clear() {
  proposals = {};
  el('prefill-proposals').innerHTML = '';
  el('prefill-info').textContent = '';
  el('prefill-accept-all').hidden = true;
}

async function suggest() {
  if (!state.curSentId) return;
  const source = el('prefill-source').value;
  const info = el('prefill-info');
  info.textContent = '…';
  try {
    // "review conflicts" also asks for already-anchored variables where the
    // source disagrees; those chips render amber and accepting one replaces
    // the existing anchor.
    const data = await api.prefill(state.curSentId, source,
                                   el('prefill-all').checked);
    proposals = data.proposals || {};
    const n = Object.keys(proposals).length;
    info.textContent = n ? `${n} proposal${n > 1 ? 's' : ''} (${data.source})`
                         : `nothing to propose (${data.source})`;
    el('prefill-accept-all').hidden = (n === 0);
    render();
  } catch (e) {
    info.textContent = e.message;
    proposals = {};
    render();
  }
}

function render() {
  const box = el('prefill-proposals');
  box.innerHTML = '';
  for (const [v, p] of Object.entries(proposals)) {
    const chip = document.createElement('span');
    chip.className = 'proposal' + (p.conflict ? ' conflict' : '');
    chip.innerHTML =
      `<span class="p-var">${esc(v)}</span>` +
      `<span class="p-arrow">→</span>` +
      `<span class="p-form">${esc(p.form)} (${esc(p.token_id)})</span>` +
      `<span class="p-accept" title="Accept this anchor">✓</span>`;
    chip.querySelector('.p-accept').addEventListener('click', () => accept(v));
    box.appendChild(chip);
  }
}

function accept(v) {
  const p = proposals[v];
  if (!p) return;
  _accept(v, p.token_id);
  delete proposals[v];
  render();
  const n = Object.keys(proposals).length;
  el('prefill-accept-all').hidden = (n === 0);
  el('prefill-info').textContent = n ? `${n} left` : 'all accepted';
  _rerender();
}

function acceptAll() {
  for (const v of Object.keys(proposals)) {
    const p = proposals[v];
    if (p) _accept(v, p.token_id);
  }
  proposals = {};
  render();
  el('prefill-accept-all').hidden = true;
  el('prefill-info').textContent = 'all accepted';
  _rerender();
}

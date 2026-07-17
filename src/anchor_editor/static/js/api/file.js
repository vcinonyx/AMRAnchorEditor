// api/file.js — the CLI backend: the server holds the corpus and the anchors.
//
// This is the original client. The server owns the corpus folder, so every
// question is a fetch and saving means writing files on the machine running
// the editor. Used by the local `anchor-editor DATA_DIR` mode only.

async function json(res) {
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).error || msg; } catch (e) { /* keep statusText */ }
    throw new Error(msg);
  }
  return res.json();
}

export function getSentence(sid) {
  return fetch('/sentence/' + encodeURIComponent(sid)).then(json);
}

export function getGraphs(sid) {
  return fetch('/graphs/' + encodeURIComponent(sid)).then(json);
}

export function save(patch) {
  return fetch('/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  }).then(json);
}

export function prefill(sid, source, all = false) {
  const q = new URLSearchParams({ source });
  if (all) q.set('all', '1');
  return fetch('/prefill/' + encodeURIComponent(sid) + '?' + q, { method: 'POST' })
    .then(json);
}

export function getStatus() {
  return fetch('/status').then(json);
}

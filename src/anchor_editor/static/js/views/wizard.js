// views/wizard.js — turning two files into a corpus you can anchor.
//
// The whole point of this screen is to fail informatively. AMR and CoNLL-U are
// joined on sentence id, and when the ids do not line up there is nothing to
// anchor and nothing to draw — so the server reports what each side actually
// looks like, and this view shows it before anything is stored.
//
// The upload happens once. After this, the corpus lives in the browser and
// only single sentences are ever sent anywhere.

import { el, esc } from '../state.js';
import { importBundle } from './library.js';

let _open = () => {};
const picked = { amr: null, conllu: null, anchors: null };

export function init({ onOpen }) {
  _open = onOpen;
  bind('file-amr', 'amr', 'report-amr', describeAmr);
  bind('file-conllu', 'conllu', 'report-conllu', describeConllu);
  bind('file-anchors', 'anchors', 'report-anchors', describeAnchors);
  el('create-btn').addEventListener('click', create);
}

export function reset() {
  picked.amr = picked.conllu = picked.anchors = null;
  ['file-amr', 'file-conllu', 'file-anchors'].forEach(id => { el(id).value = ''; });
  ['report-amr', 'report-conllu', 'report-anchors'].forEach(id => {
    el(id).textContent = '';
    el(id).className = 'file-report';
  });
  el('corpus-name').value = '';
  el('create-status').textContent = '';
  el('diagnostics').hidden = true;
  el('create-btn').disabled = true;
}

function bind(inputId, slot, reportId, describe) {
  el(inputId).addEventListener('change', async event => {
    const file = event.target.files[0];
    picked[slot] = file || null;
    const report = el(reportId);
    if (!file) { report.textContent = ''; return; }
    const text = await file.text();
    picked[slot] = { file, text };
    const verdict = describe(text, file);
    report.textContent = verdict.message;
    report.className = 'file-report ' + (verdict.ok ? 'good' : 'bad');
    if (slot === 'amr' && !el('corpus-name').value) {
      el('corpus-name').value = file.name.replace(/\.(amr\.)?(txt|amr)$/i, '');
    }
    el('create-btn').disabled = !(picked.amr && picked.conllu);
  });
}

// Local sniffing only: enough to tell someone they picked the wrong file
// before an upload, never a second parser. The server decides what is real.

function describeAmr(text) {
  const ids = (text.match(/^#\s*::(?:sent_)?id\s+\S+/gm) || []).length;
  if (!ids) {
    return { ok: false, message: "No '# ::id' lines found — is this an AMR corpus?" };
  }
  return { ok: true, message: `${ids} AMR sentence${ids === 1 ? '' : 's'}` };
}

function describeConllu(text) {
  const ids = (text.match(/^#\s*sent_id\s*=/gm) || []).length;
  if (!ids) {
    return { ok: false, message: "No '# sent_id =' lines found — is this CoNLL-U?" };
  }
  return { ok: true, message: `${ids} parsed sentence${ids === 1 ? '' : 's'}` };
}

function describeAnchors(text) {
  try {
    const data = JSON.parse(text);
    const n = Object.keys(data).length;
    return { ok: true, message: `${n} sentence${n === 1 ? '' : 's'} with anchors` };
  } catch (_) {
    return { ok: false, message: 'Not valid JSON.' };
  }
}

async function create() {
  const button = el('create-btn');
  const status = el('create-status');
  button.disabled = true;
  status.textContent = 'Reading…';
  el('diagnostics').hidden = true;

  const form = new FormData();
  form.append('amr', new Blob([picked.amr.text]), picked.amr.file.name);
  form.append('conllu', new Blob([picked.conllu.text]), picked.conllu.file.name);
  if (picked.anchors) {
    form.append('anchors', new Blob([picked.anchors.text]), picked.anchors.file.name);
  }

  try {
    const res = await fetch('/api/corpus', { method: 'POST', body: form });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || `upload failed (${res.status})`);

    showDiagnostics(body.diagnostics, body.counts);
    status.textContent = 'Saving to this browser…';
    const corpusId = await importBundle({
      name: el('corpus-name').value.trim() || picked.amr.file.name,
      sentences: body.sentences,
      anchors: body.anchors || null,
      counts: body.counts,
      diagnostics: body.diagnostics,
    });
    reset();
    _open(corpusId);
  } catch (error) {
    status.textContent = '';
    showDiagnostics([error.message || String(error)], null, true);
    button.disabled = false;
  }
}

function showDiagnostics(notes, counts, isError = false) {
  const box = el('diagnostics');
  const lines = [];
  if (counts) {
    lines.push(`<p class="ok">Built ${counts.sentences} sentences · `
      + `${counts.anchorable} anchorable variables `
      + `(${counts.variables} in total, the rest structural).</p>`);
  }
  for (const note of notes || []) {
    lines.push(`<p class="${isError ? 'bad' : 'note'}">${esc(note)}</p>`);
  }
  box.innerHTML = lines.join('');
  box.hidden = !lines.length;
}

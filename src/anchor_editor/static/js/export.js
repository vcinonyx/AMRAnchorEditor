// export.js — getting work back out of the browser.
//
// Storage here is durable but not portable: it belongs to one browser profile
// on one machine, and clearing site data takes it. Export is therefore not a
// convenience, it is the only way a session becomes something you can keep,
// share, or feed to the rest of a pipeline.
//
// Three shapes, because the file-mode workflow had three uses for one:
//
//   merged   {sentId: {var: token}} — the anchor dict, what a pipeline wants
//   changes  only what differs from an imported dict — the review diff
//   corpus   sentences and anchors together — a backup this tool can reopen

import * as db from './db.js';

export function download(filename, text) {
  const blob = new Blob([text], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Revoked on the next tick: Safari needs the object alive during the click.
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

const slug = name => (name || 'corpus').replace(/[^\w.-]+/g, '_').slice(0, 60);

export async function exportAnchors(corpusId, kind = 'merged') {
  const corpus = await db.getCorpus(corpusId);
  const anchors = kind === 'changes'
    ? await db.exportChanges(corpusId)
    : await db.exportMerged(corpusId);
  const suffix = kind === 'changes' ? 'changes' : 'anchors';
  download(`${slug(corpus && corpus.name)}.${suffix}.json`,
           JSON.stringify(anchors, null, 2));
  return Object.keys(anchors).length;
}

/** A whole corpus — the same shape the demo corpora ship in, so it reopens. */
export async function exportCorpus(corpusId) {
  const [corpus, sentences, anchors] = await Promise.all([
    db.getCorpus(corpusId), db.allSentences(corpusId), db.exportMerged(corpusId),
  ]);
  const bundle = {
    format: 'anchor-editor-corpus',
    version: db.SCHEMA_VERSION,
    name: corpus ? corpus.name : corpusId,
    sentences: sentences.map(s => ({
      sent_id: s.sentId,
      sentence: s.sentence,
      penman: s.penman,
      ud_tokens: s.udTokens,
      ud_graph: s.udGraph,
      vars: s.vars,
    })),
    anchors,
  };
  download(`${slug(bundle.name)}.corpus.json`, JSON.stringify(bundle));
  return bundle.sentences.length;
}

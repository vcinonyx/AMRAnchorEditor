// api/local.js — the web backend: the browser holds the corpus and the anchors.
//
// Same five calls as the CLI backend, answered differently. Anything about
// *this* corpus is read straight out of IndexedDB, with no request at all.
// Only the two things that genuinely need Python cross the network:
//
//   * drawing a graph  — Graphviz is a binary, and there is no point shipping
//                        a layout engine to the page for it;
//   * pre-filling      — so `is_excluded` and the matcher keep exactly one
//                        definition, the one the CLI uses.
//
// Both are pure functions of a single sentence, so each request carries that
// sentence and nothing else. The corpus crossed the wire once, at ingest.

import { state } from '../state.js';
import * as db from '../db.js';

async function json(res) {
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).error || msg; } catch (e) { /* keep statusText */ }
    throw new Error(msg);
  }
  return res.json();
}

function post(path, body) {
  return fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(json);
}

/** Join the stored sentence with the anchors in force, in the editor's shape. */
export async function getSentence(sid) {
  const [record, anchors] = await Promise.all([
    db.getSentence(state.corpusId, sid),
    db.effectiveAnchors(state.corpusId, sid),
  ]);
  if (!record) throw new Error(`unknown sentence id: ${sid}`);

  const vars = {};
  for (const [variable, info] of Object.entries(record.vars || {})) {
    const uid = anchors[variable] || null;
    vars[variable] = {
      concept: info.concept,
      excluded: info.excluded,
      anchor: uid,
      anchor_form: uid ? (record.udTokens[String(uid)] || {}).form || null : null,
    };
  }
  return {
    sentence: record.sentence,
    ud_tokens: record.udTokens,
    vars,
    penman: record.penman,
  };
}

/**
 * Rendered graphs are cached per sentence: a sentence's Penman and parse never
 * change once ingested, so the pair (corpus, sentence) identifies the drawing
 * exactly. Surviving a reload matters more than the memory — it is the
 * difference between a corpus that feels instant on revisit and one that
 * re-renders every graph.
 */
export async function getGraphs(sid) {
  const key = `${state.corpusId}::${sid}`;
  const hit = await db.cachedSvg(key);
  if (hit) return { amr_svg: hit.amr_svg, ud_svg: hit.ud_svg };

  const record = await db.getSentence(state.corpusId, sid);
  if (!record) throw new Error(`unknown sentence id: ${sid}`);
  const drawn = await post('/api/graphs', {
    penman: record.penman, ud_graph: record.udGraph,
  });
  await db.cacheSvg(key, { amr_svg: drawn.amr_svg, ud_svg: drawn.ud_svg });
  return drawn;
}

/** Autosave. There is no server holding this — an unwritten edit is lost. */
export async function save(patch) {
  await db.applyPatch(state.corpusId, patch, 'manual');
  return { ok: true, saved_to: 'browser storage' };
}

export async function prefill(sid, source, all = false) {
  const [record, anchors] = await Promise.all([
    db.getSentence(state.corpusId, sid),
    db.effectiveAnchors(state.corpusId, sid),
  ]);
  if (!record) throw new Error(`unknown sentence id: ${sid}`);
  return post('/api/prefill', {
    source,
    all: all ? 1 : 0,
    penman: record.penman,
    ud_graph: record.udGraph,
    ud_tokens: record.udTokens,
    anchors,
  });
}

export function getStatus() {
  return db.progress(state.corpusId);
}

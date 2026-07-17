// db.js — everything the tool remembers, in IndexedDB.
//
// The server keeps nothing, so this file is the only place a corpus and a
// session of anchoring exist. Three rules follow from that.
//
//   * Anchors are filed under the corpus they belong to. Sentence ids are not
//     unique across corpora — FraCaS and PUD both use ids like `snt1` — so
//     without namespacing one corpus would inherit another's anchoring.
//
//   * Every entry records where it came from. An anchor a person placed is
//     distinguishable from one the matcher guessed; otherwise a bulk "accept
//     all" is indistinguishable from a curated decision the moment it lands.
//
//   * The dict you imported is never edited. An import is written once to a
//     frozen `imported` set; your edits accumulate in a separate `working`
//     set as a patch, with `null` meaning "deleted". The anchors in force are
//     the two merged. That is the file-mode guarantee — the dict you loaded is
//     never written — with no filesystem to enforce it.
//
// localStorage is not an option here: a corpus with its parses is megabytes,
// and localStorage is a ~5 MB synchronous string store.

const DB_NAME = 'anchor_editor';
const DB_VERSION = 1;
export const SCHEMA_VERSION = 1;

export const IMPORTED = 'imported';
export const WORKING = 'working';

/** Sources a person stands behind, which a bulk run must not overwrite. */
export const CURATED = ['manual', 'imported'];

let _db = null;

export function open() {
  if (_db) return Promise.resolve(_db);
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      db.createObjectStore('corpora', { keyPath: 'id' });
      const sentences = db.createObjectStore('sentences',
        { keyPath: ['corpusId', 'sentId'] });
      sentences.createIndex('by_corpus', 'corpusId');
      const anchors = db.createObjectStore('anchors',
        { keyPath: ['corpusId', 'setId', 'sentId'] });
      anchors.createIndex('by_corpus_set', ['corpusId', 'setId']);
      anchors.createIndex('by_corpus', 'corpusId');
      db.createObjectStore('svgCache', { keyPath: 'hash' });
      db.createObjectStore('meta', { keyPath: 'key' });
    };
    req.onsuccess = () => { _db = req.result; resolve(_db); };
    req.onerror = () => reject(req.error);
  });
}

// ── promise wrappers ────────────────────────────────────────────────────

function tx(stores, mode) {
  return open().then(db => db.transaction(stores, mode));
}

function done(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(describe(request.error));
  });
}

function finished(transaction) {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onabort = transaction.onerror = () => reject(describe(transaction.error));
  });
}

/**
 * Quota exhaustion and private browsing both surface here. Swallowing them
 * would leave the page showing anchors that were never stored.
 */
function describe(error) {
  if (error && error.name === 'QuotaExceededError') {
    return new Error('Browser storage is full — this was not saved. '
      + 'Export your work, then delete a corpus you have finished with.');
  }
  return error || new Error('Storage error');
}

// ── corpora ─────────────────────────────────────────────────────────────

export async function listCorpora() {
  const store = (await tx(['corpora'], 'readonly')).objectStore('corpora');
  const rows = await done(store.getAll());
  return rows.sort((a, b) => (b.openedAt || '').localeCompare(a.openedAt || ''));
}

export async function getCorpus(corpusId) {
  const store = (await tx(['corpora'], 'readonly')).objectStore('corpora');
  return done(store.get(corpusId));
}

/**
 * Store a corpus and its sentences in one transaction: a half-written corpus
 * is worse than none, because the sentence list would lie about its contents.
 */
export async function putCorpus(corpus, records) {
  const t = await tx(['corpora', 'sentences'], 'readwrite');
  const sentences = t.objectStore('sentences');
  const sentIds = [];
  for (const rec of records) {
    sentIds.push(rec.sent_id);
    sentences.put({
      corpusId: corpus.id,
      sentId: rec.sent_id,
      sentence: rec.sentence,
      penman: rec.penman,
      udTokens: rec.ud_tokens,
      udGraph: rec.ud_graph,
      vars: rec.vars,
    });
  }
  t.objectStore('corpora').put({
    ...corpus,
    sentIds,
    createdAt: corpus.createdAt || new Date().toISOString(),
    openedAt: new Date().toISOString(),
  });
  await finished(t);
  return sentIds;
}

export async function touchCorpus(corpusId) {
  const t = await tx(['corpora'], 'readwrite');
  const store = t.objectStore('corpora');
  const corpus = await done(store.get(corpusId));
  if (corpus) store.put({ ...corpus, openedAt: new Date().toISOString() });
  return finished(t);
}

export async function deleteCorpus(corpusId) {
  const t = await tx(['corpora', 'sentences', 'anchors'], 'readwrite');
  t.objectStore('corpora').delete(corpusId);
  for (const [name, index] of [['sentences', 'by_corpus'], ['anchors', 'by_corpus']]) {
    const store = t.objectStore(name);
    const keys = await done(store.index(index).getAllKeys(IDBKeyRange.only(corpusId)));
    keys.forEach(key => store.delete(key));
  }
  return finished(t);
}

// ── sentences ───────────────────────────────────────────────────────────

export async function getSentence(corpusId, sentId) {
  const store = (await tx(['sentences'], 'readonly')).objectStore('sentences');
  return done(store.get([corpusId, sentId]));
}

export async function allSentences(corpusId) {
  const store = (await tx(['sentences'], 'readonly')).objectStore('sentences');
  return done(store.index('by_corpus').getAll(IDBKeyRange.only(corpusId)));
}

// ── anchors ─────────────────────────────────────────────────────────────

async function setEntries(corpusId, setId) {
  const store = (await tx(['anchors'], 'readonly')).objectStore('anchors');
  const rows = await done(
    store.index('by_corpus_set').getAll(IDBKeyRange.only([corpusId, setId])));
  return rows;
}

/** The imported baseline with the working patch applied. */
export function merge(baseline, patch) {
  const out = { ...(baseline || {}) };
  for (const [variable, tokenId] of Object.entries(patch || {})) {
    if (tokenId === null || tokenId === '') delete out[variable];
    else out[variable] = String(tokenId);
  }
  return out;
}

export async function effectiveAnchors(corpusId, sentId) {
  const store = (await tx(['anchors'], 'readonly')).objectStore('anchors');
  const [base, work] = await Promise.all([
    done(store.get([corpusId, IMPORTED, sentId])),
    done(store.get([corpusId, WORKING, sentId])),
  ]);
  return merge(base && base.anchors, work && work.anchors);
}

/**
 * Apply a merge-patch to the working set. Only the variables named change, so
 * two tabs editing different variables cannot clobber each other, and `null`
 * survives as a tombstone that hides an imported anchor.
 */
export async function applyPatch(corpusId, patch, source = 'manual') {
  const t = await tx(['anchors'], 'readwrite');
  const store = t.objectStore('anchors');
  for (const [sentId, updates] of Object.entries(patch)) {
    const existing = await done(store.get([corpusId, WORKING, sentId]));
    const anchors = { ...((existing && existing.anchors) || {}) };
    for (const [variable, tokenId] of Object.entries(updates)) {
      anchors[variable] = (tokenId === null || tokenId === '') ? null : String(tokenId);
    }
    store.put({
      corpusId, setId: WORKING, sentId, anchors, source,
      savedAt: new Date().toISOString(),
    });
  }
  return finished(t);
}

/** Write the imported baseline. Once per corpus, and never touched again. */
export async function importAnchors(corpusId, dict) {
  const t = await tx(['anchors'], 'readwrite');
  const store = t.objectStore('anchors');
  const savedAt = new Date().toISOString();
  let count = 0;
  for (const [sentId, anchors] of Object.entries(dict || {})) {
    store.put({ corpusId, setId: IMPORTED, sentId, anchors,
                source: 'imported', frozen: true, savedAt });
    count += Object.keys(anchors).length;
  }
  await finished(t);
  return count;
}

// ── progress + export ───────────────────────────────────────────────────

/**
 * Anchoring progress for a whole corpus, computed here rather than asked of
 * the server: `excluded` was decided once at ingest and stored per variable,
 * so counting is arithmetic, not a second opinion about what is anchorable.
 */
export async function progress(corpusId) {
  const [sentences, base, work] = await Promise.all([
    allSentences(corpusId), setEntries(corpusId, IMPORTED), setEntries(corpusId, WORKING),
  ]);
  const byId = new Map();
  base.forEach(row => byId.set(row.sentId, { ...row.anchors }));
  work.forEach(row => byId.set(row.sentId, merge(byId.get(row.sentId), row.anchors)));

  const totals = { sentences: sentences.length, anchorable: 0, anchored: 0, excluded: 0 };
  for (const sentence of sentences) {
    const anchors = byId.get(sentence.sentId) || {};
    for (const [variable, info] of Object.entries(sentence.vars || {})) {
      if (info.excluded) { totals.excluded += 1; continue; }
      totals.anchorable += 1;
      if (anchors[variable]) totals.anchored += 1;
    }
  }
  return totals;
}

/** `{sentId: {var: tokenId}}` — imported and edits merged, empties dropped. */
export async function exportMerged(corpusId) {
  const [base, work] = await Promise.all([
    setEntries(corpusId, IMPORTED), setEntries(corpusId, WORKING),
  ]);
  const byId = new Map();
  base.forEach(row => byId.set(row.sentId, { ...row.anchors }));
  work.forEach(row => byId.set(row.sentId, merge(byId.get(row.sentId), row.anchors)));
  const out = {};
  for (const [sentId, anchors] of [...byId].sort()) {
    if (Object.keys(anchors).length) out[sentId] = anchors;
  }
  return out;
}

/** Only what differs from the imported dict — the review diff. */
export async function exportChanges(corpusId) {
  const [base, work] = await Promise.all([
    setEntries(corpusId, IMPORTED), setEntries(corpusId, WORKING),
  ]);
  const baseline = new Map(base.map(row => [row.sentId, row.anchors || {}]));
  const out = {};
  for (const row of work) {
    const was = baseline.get(row.sentId) || {};
    const changed = {};
    for (const [variable, tokenId] of Object.entries(row.anchors || {})) {
      const before = was[variable];
      const after = tokenId === null ? null : String(tokenId);
      if ((before || null) !== after) changed[variable] = after;
    }
    if (Object.keys(changed).length) out[row.sentId] = changed;
  }
  return out;
}

// ── rendered graphs ─────────────────────────────────────────────────────

const SVG_CACHE_MAX = 400;

export async function cachedSvg(hash) {
  const store = (await tx(['svgCache'], 'readonly')).objectStore('svgCache');
  return done(store.get(hash));
}

export async function cacheSvg(hash, value) {
  const t = await tx(['svgCache'], 'readwrite');
  const store = t.objectStore('svgCache');
  store.put({ hash, ...value, usedAt: Date.now() });
  const keys = await done(store.getAllKeys());
  if (keys.length > SVG_CACHE_MAX) {
    // Rendered graphs are the only expendable thing in here: they are a pure
    // function of a sentence and can always be drawn again.
    const rows = await done(store.getAll());
    rows.sort((a, b) => a.usedAt - b.usedAt)
        .slice(0, rows.length - SVG_CACHE_MAX)
        .forEach(row => store.delete(row.hash));
  }
  return finished(t).catch(() => {});   // a cache miss is never worth an error
}

// ── storage health ──────────────────────────────────────────────────────

const storageApi = () =>
  (typeof navigator !== 'undefined' && navigator.storage) || null;

/** Ask the browser not to evict this data under pressure. Best effort. */
export async function requestPersistence() {
  const api = storageApi();
  if (!api || !api.persist) return null;
  try { return await api.persist(); } catch (_) { return null; }
}

export async function storageEstimate() {
  const api = storageApi();
  if (!api || !api.estimate) return null;
  try { return await api.estimate(); } catch (_) { return null; }
}

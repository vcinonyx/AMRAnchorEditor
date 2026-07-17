// db.test.mjs — the browser store, headless.
//
// The store is the only stateful thing that moved into the page, so it is the
// only JavaScript worth testing on its own. What is checked here is exactly
// what the file-mode tests check on the Python side: that an import is never
// overwritten, that a patch means only what it names, and that two corpora
// cannot bleed into each other.
//
//   node --test tests/js

import 'fake-indexeddb/auto';
import test from 'node:test';
import assert from 'node:assert/strict';

const db = await import('../../src/anchor_editor/static/js/db.js');

const sentence = (sentId, vars) => ({
  sent_id: sentId,
  sentence: 'The dog runs.',
  penman: '(r / run-01 :ARG0 (d / dog))',
  ud_tokens: { 1: { form: 'The' }, 2: { form: 'dog' }, 3: { form: 'runs' } },
  ud_graph: { nodes: {}, edges: [] },
  vars,
});

const RUN_DOG = {
  r: { concept: 'run-01', excluded: false },
  d: { concept: 'dog', excluded: false },
};

async function corpus(id, sentIds = ['s1']) {
  await db.putCorpus({ id, name: id, source: 'upload' },
    sentIds.map(sid => sentence(sid, RUN_DOG)));
  return id;
}

test('a stored corpus comes back with its sentences', async () => {
  await corpus('c-basic', ['s1', 's2']);
  const stored = await db.getCorpus('c-basic');
  assert.deepEqual(stored.sentIds, ['s1', 's2']);
  const s = await db.getSentence('c-basic', 's2');
  assert.equal(s.udTokens['2'].form, 'dog');
  assert.equal(s.vars.d.concept, 'dog');
});

test('edits are a patch: only the variables named change', async () => {
  await corpus('c-patch');
  await db.applyPatch('c-patch', { s1: { d: '2' } });
  await db.applyPatch('c-patch', { s1: { r: '3' } });
  assert.deepEqual(await db.effectiveAnchors('c-patch', 's1'), { d: '2', r: '3' });
});

test('an imported dict is never edited, only shadowed', async () => {
  await corpus('c-import');
  await db.importAnchors('c-import', { s1: { d: '2', r: '3' } });

  await db.applyPatch('c-import', { s1: { d: '1' } });    // correct one
  await db.applyPatch('c-import', { s1: { r: null } });   // delete the other
  assert.deepEqual(await db.effectiveAnchors('c-import', 's1'), { d: '1' });

  // ...and the baseline is still exactly what was imported, which is what
  // makes "only my changes" a meaningful export.
  assert.deepEqual(await db.exportChanges('c-import'), { s1: { d: '1', r: null } });
  assert.deepEqual(await db.exportMerged('c-import'), { s1: { d: '1' } });
});

test('re-anchoring to the imported value is not a change', async () => {
  await corpus('c-noop');
  await db.importAnchors('c-noop', { s1: { d: '2' } });
  await db.applyPatch('c-noop', { s1: { d: '2' } });
  assert.deepEqual(await db.exportChanges('c-noop'), {});
});

test('anchors are namespaced by corpus', async () => {
  // Both corpora use the sentence id "s1" — FraCaS and PUD really do collide
  // like this, and without namespacing one would inherit the other's work.
  await corpus('c-one');
  await corpus('c-two');
  await db.applyPatch('c-one', { s1: { d: '2' } });
  assert.deepEqual(await db.effectiveAnchors('c-two', 's1'), {});
});

test('progress counts anchorable variables, not all of them', async () => {
  await db.putCorpus({ id: 'c-prog', name: 'p' }, [
    sentence('s1', { ...RUN_DOG, n: { concept: 'name', excluded: true } }),
  ]);
  await db.applyPatch('c-prog', { s1: { d: '2' } });
  const p = await db.progress('c-prog');
  assert.deepEqual(p, { sentences: 1, anchorable: 2, anchored: 1, excluded: 1 });
});

test('a tombstone hides an imported anchor from the count', async () => {
  await corpus('c-tomb');
  await db.importAnchors('c-tomb', { s1: { d: '2', r: '3' } });
  await db.applyPatch('c-tomb', { s1: { d: null } });
  assert.deepEqual((await db.progress('c-tomb')).anchored, 1);
});

test('deleting a corpus takes its sentences and anchors with it', async () => {
  await corpus('c-gone');
  await db.applyPatch('c-gone', { s1: { d: '2' } });
  await db.deleteCorpus('c-gone');
  assert.equal(await db.getCorpus('c-gone'), undefined);
  assert.equal(await db.getSentence('c-gone', 's1'), undefined);
  assert.deepEqual(await db.exportMerged('c-gone'), {});
});

test('merge() applies a patch, with null meaning removed', () => {
  assert.deepEqual(db.merge({ a: '1', b: '2' }, { b: null, c: 3 }),
                   { a: '1', c: '3' });
  assert.deepEqual(db.merge(null, null), {});
});

test('rendered graphs are cached and trimmed, never lost work', async () => {
  await db.cacheSvg('k1', { amr_svg: '<svg/>', ud_svg: '<svg/>' });
  const hit = await db.cachedSvg('k1');
  assert.equal(hit.amr_svg, '<svg/>');
  assert.equal(await db.cachedSvg('missing'), undefined);
});

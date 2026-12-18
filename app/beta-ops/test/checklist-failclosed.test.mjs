import test from 'node:test';
import assert from 'node:assert/strict';
import { reconcileChecklist, mapOngoingNumbers } from '../src/checklist-reconcile.mjs';

test('empty or partial expected counts cannot pass a drifted checklist', () => {
  assert.equal(reconcileChecklist('', {}).ok, false);
  assert.equal(reconcileChecklist('- DONE: a\n- BUILT: b', { DONE: 1 }).ok, false);
  assert.equal(reconcileChecklist('- DONE: a', null).ok, false);
  assert.equal(reconcileChecklist('- DONE: a', { DONE: '1' }).ok, false);
  assert.equal(reconcileChecklist('- DONE: a', { DONE: 1, FOO: undefined }).ok, false);
  assert.equal(reconcileChecklist('- BUILT: a', { BUILT: 1, ONGOING: 2 }).ok, false);
});

test('empty and duplicate titles are named problems', () => {
  const empty = reconcileChecklist('- DONE:', { DONE: 1 });
  assert.equal(empty.ok, false);
  assert.match(empty.problems.join(' '), /empty title/);
  const dup = reconcileChecklist('- DONE: same item\n- BUILT: Same  item', { DONE: 1, BUILT: 1 });
  assert.equal(dup.ok, false);
  assert.match(dup.problems.join(' '), /duplicate title/);
});

test('near miss label lines are not silently dropped', () => {
  for (const line of ['- done: a', ' - DONE: a', '- DONE : a', '- DONE a']) {
    const r = reconcileChecklist(line, { DONE: 1 });
    assert.equal(r.ok, false, line);
    assert.match(r.problems.join(' '), /malformed checklist line/, line);
  }
});

test('non string text and duplicate built numbers fail closed', () => {
  assert.equal(reconcileChecklist(null, { DONE: 0 }).ok, false);
  assert.throws(
    () => mapOngoingNumbers(
      [{ ongoing: 1, overall: 1, title: 'a' }, { ongoing: 1, overall: 2, title: 'b' }],
      [1],
    ),
    /duplicate BUILT item number 1/,
  );
  assert.throws(() => mapOngoingNumbers(null, [1]), /items must be an array/);
  assert.throws(() => mapOngoingNumbers([], '1'), /numbers must be an array/);
  assert.throws(() => mapOngoingNumbers([], [1.5]), /no BUILT item/);
});

test('honest fixture still passes with omitted zero labels', () => {
  const old = ['- DONE: a', '- ONGOING: b', '- PENDING: c'].join('\n');
  assert.equal(reconcileChecklist(old, { DONE: 1, ONGOING: 1, PENDING: 1 }).ok, true);
});

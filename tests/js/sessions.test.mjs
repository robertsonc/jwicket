import test from 'node:test';
import assert from 'node:assert/strict';
import { sessionReadProgress } from '../../src/jwicket/static/js/views/sessions.js';

test('session read progress shows initial status immediately and uses elapsed, not predicted, time', () => {
  assert.deepEqual(sessionReadProgress(0, false, true), { text: 'Reading sessions from Junos…', elapsed: '' });
  assert.deepEqual(sessionReadProgress(26_348, false, false), {
    text: 'Reading sessions from Junos…', elapsed: '26s elapsed',
  });
});

test('session refresh suppresses quick flashes and identifies results for previous device filters', () => {
  assert.equal(sessionReadProgress(999, true, false), null);
  assert.deepEqual(sessionReadProgress(1_000, true, false), {
    text: 'Refreshing… showing the last successful read.', elapsed: '1s elapsed',
  });
  assert.deepEqual(sessionReadProgress(2_490, true, true), {
    text: 'Refreshing… using the last read from the previous device filters.', elapsed: '2s elapsed',
  });
});

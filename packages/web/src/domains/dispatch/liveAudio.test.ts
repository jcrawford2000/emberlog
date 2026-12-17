import assert from 'node:assert/strict';
import test from 'node:test';
import { LIVE_MAX_AGE_MS, playableQueue, takeUnseen } from './liveAudio.ts';

const NOW = Date.parse('2026-12-17T17:00:00Z');
const incident = (id: number, ageMs = 0) => ({ id, dispatched_at: new Date(NOW - ageMs).toISOString() });
const ids = (incidents: { id: number }[]) => incidents.map(({ id }) => id);
const all = () => true;

test('takeUnseen returns each new incident once, oldest first', () => {
  const seen = new Set([1, 2]);
  const feed = [incident(5), incident(4), incident(2), incident(1)];
  assert.deepEqual(ids(takeUnseen(feed, seen)), [4, 5]);
  assert.deepEqual(takeUnseen(feed, seen), []);
  assert.deepEqual(ids(takeUnseen([incident(3), ...feed], seen)), [3]);
});

test('takeUnseen leaves the feed order alone', () => {
  const feed = [incident(2), incident(1)];
  takeUnseen(feed, new Set());
  assert.deepEqual(ids(feed), [2, 1]);
});

test('playableQueue drops dispatches over five minutes old', () => {
  const queue = [incident(1, LIVE_MAX_AGE_MS + 1), incident(2, LIVE_MAX_AGE_MS), incident(3)];
  assert.deepEqual(ids(playableQueue(queue, all, NOW)), [2, 3]);
});

test('playableQueue drops dispatches the filters now hide', () => {
  const queue = [incident(1), incident(2), incident(3)];
  assert.deepEqual(ids(playableQueue(queue, ({ id }) => id !== 2, NOW)), [1, 3]);
});

test('playableQueue drops an unreadable timestamp', () => {
  assert.deepEqual(playableQueue([{ id: 1, dispatched_at: 'soon' }], all, NOW), []);
});

import assert from 'node:assert/strict';
import test from 'node:test';
import { LIVE_MAX_DELAY_MS, LIVE_MAX_WAIT_MS, playableQueue, takeUnseen } from './liveAudio.ts';

const NOW = Date.parse('2026-12-17T17:00:00Z');
const incident = (id: number, { waitedMs = 0, delayMs = 30_000 } = {}) => ({
  id,
  dispatched_at: new Date(NOW - waitedMs - delayMs).toISOString(),
  created_at: new Date(NOW - waitedMs).toISOString(),
});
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

test('playableQueue drops dispatches that waited over five minutes', () => {
  const queue = [
    incident(1, { waitedMs: LIVE_MAX_WAIT_MS + 1 }),
    incident(2, { waitedMs: LIVE_MAX_WAIT_MS }),
    incident(3),
  ];
  assert.deepEqual(ids(playableQueue(queue, all, NOW)), [2, 3]);
});

test('playableQueue keeps late arrivals from a long recording, but not recovered ones', () => {
  const queue = [
    incident(1, { delayMs: LIVE_MAX_DELAY_MS + 1 }),
    incident(2, { delayMs: LIVE_MAX_DELAY_MS, waitedMs: LIVE_MAX_WAIT_MS }),
    incident(3, { delayMs: 6 * 60_000 }),
  ];
  assert.deepEqual(ids(playableQueue(queue, all, NOW)), [2, 3]);
});

test('playableQueue drops dispatches the filters now hide', () => {
  const queue = [incident(1), incident(2), incident(3)];
  assert.deepEqual(ids(playableQueue(queue, ({ id }) => id !== 2, NOW)), [1, 3]);
});

test('playableQueue drops an unreadable timestamp', () => {
  const good = incident(1);
  assert.deepEqual(playableQueue([{ ...good, dispatched_at: 'soon' }, { ...good, created_at: '' }], all, NOW), []);
});

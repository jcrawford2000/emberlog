import { strict as assert } from 'node:assert';
import test from 'node:test';

import { formatFullTimestamp, formatRelativeTime } from './time.ts';

const NOW = Date.parse('2026-12-05T08:00:00Z');
const ago = (ms: number) => new Date(NOW - ms).toISOString();

test('relative time reads as minutes, hours, then days', () => {
  assert.equal(formatRelativeTime(ago(5_000), NOW), 'just now');
  assert.equal(formatRelativeTime(ago(59_000), NOW), 'just now');
  assert.equal(formatRelativeTime(ago(3 * 60_000), NOW), '3 min ago');
  assert.equal(formatRelativeTime(ago(59 * 60_000 + 59_000), NOW), '59 min ago');
  assert.equal(formatRelativeTime(ago(2 * 3_600_000 + 5 * 60_000), NOW), '2 hr ago');
  assert.equal(formatRelativeTime(ago(26 * 3_600_000), NOW), '1 day ago');
  assert.equal(formatRelativeTime(ago(71 * 86_400_000), NOW), '71 days ago');
});

test('relative time handles clock skew and bad input', () => {
  assert.equal(formatRelativeTime(new Date(NOW + 30_000).toISOString(), NOW), 'just now');
  assert.equal(formatRelativeTime('not a date', NOW), 'unknown');
});

test('full timestamp includes date and seconds', () => {
  const full = formatFullTimestamp('2026-12-05T07:26:04Z');
  assert.match(full, /2026/);
  assert.match(full, /\d{1,2}:26:04/);
  assert.equal(formatFullTimestamp('nope'), 'Unknown time');
});

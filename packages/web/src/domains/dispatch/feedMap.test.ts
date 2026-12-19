import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MAP_WINDOW_MS, OLDEST_PIN_OPACITY, addressKey, buildMapPins, mapIncidents, pinOpacity } from './feedMap.ts';

const NOW = Date.parse('2026-12-18T09:00:00-07:00');
const MIN = 60_000;

function incident(id: number, minutesAgo: number, address: string, located = true, inferred: string | null = null) {
  return {
    id,
    dispatched_at: new Date(NOW - minutesAgo * MIN).toISOString(),
    address,
    lat: located ? 33.4 + id / 1000 : null,
    lon: located ? -112 : null,
    inferred_address: inferred,
  };
}

test('one pin per address, however it was spoken', () => {
  assert.equal(addressKey('1110 North Dysart Road'), addressKey('1110 N Dysart Rd.'));
  assert.equal(addressKey('Central Avenue and Van Buren Street'), addressKey('Central Ave & Van Buren St'));
  assert.notEqual(addressKey('1110 N Dysart Rd'), addressKey('1110 S Dysart Rd'));
});

test('shows the last 30 minutes, newest first, with a count', () => {
  const { pins } = buildMapPins(
    [incident(1, 5, '1 A St'), incident(2, 31, '2 B St'), incident(3, 2, '1 A Street'), incident(4, 20, '3 C St')],
    NOW
  );
  assert.deepEqual(pins.map((pin) => [pin.latest.id, pin.incidents.map((i) => i.id)]), [[3, [3, 1]], [4, [4]]]);
  // The pin sits where the newest dispatch is.
  assert.equal(pins[0].lat, incident(3, 2, '').lat);
});

test('another dispatch to the address restarts its 30 minutes', () => {
  // 50 and 25 minutes ago: the second keeps the first on the map.
  const chained = buildMapPins([incident(1, 50, '1 A St'), incident(2, 25, '1 A St')], NOW).pins;
  assert.deepEqual(chained[0].incidents.map((i) => i.id), [2, 1]);
  // 90 and 25 minutes ago: a gap of more than 30 minutes starts afresh.
  const separate = buildMapPins([incident(1, 90, '1 A St'), incident(2, 25, '1 A St')], NOW).pins;
  assert.deepEqual(separate[0].incidents.map((i) => i.id), [2]);
});

test('an inferred location groups by the real address', () => {
  const { pins } = buildMapPins(
    [incident(1, 3, '1110 N Isart Rd', true, '1110 N Dysart Rd'), incident(2, 1, '1110 N Dysart Rd')],
    NOW
  );
  assert.equal(pins.length, 1);
  assert.equal(pins[0].incidents.length, 2);
});

test('lists recent incidents without a location', () => {
  const { pins, unlocated } = buildMapPins(
    [incident(1, 3, '7447 Webana St', false), incident(2, 40, 'Old St', false), incident(3, 1, '1 A St')],
    NOW
  );
  assert.deepEqual(unlocated.map((i) => i.id), [1]);
  assert.equal(pins.length, 1);
});

test('pins fade with age', () => {
  assert.equal(pinOpacity(NOW, NOW), 1);
  assert.equal(pinOpacity(NOW - MAP_WINDOW_MS, NOW), OLDEST_PIN_OPACITY);
  assert.ok(pinOpacity(NOW - 15 * MIN, NOW) < 1 && pinOpacity(NOW - 15 * MIN, NOW) > OLDEST_PIN_OPACITY);
  assert.equal(pinOpacity(NOW + MIN, NOW), 1);
});

test('the table lists every incident the map stands for, newest first', () => {
  const view = buildMapPins(
    [
      incident(1, 2, '100 W Main St'),
      incident(2, 10, '100 W Main St'),
      incident(3, 5, 'Somewhere unheard', false),
      incident(4, 45, '9 E Old St'),
      incident(5, 50, 'Too old to list', false),
    ],
    NOW
  );
  assert.deepEqual(
    mapIncidents(view).map((item) => item.id),
    [1, 3, 2]
  );
});

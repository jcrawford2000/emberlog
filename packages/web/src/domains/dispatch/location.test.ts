import assert from 'node:assert/strict';
import { test } from 'node:test';
import { missingLocationLabel, normalizeLocation } from './location.ts';

const NONE = { lat: null, lon: null };

test('keeps a located incident as is', () => {
  const located = { lat: 33.4484, lon: -112.074, geocode_status: 'ok' };
  assert.deepEqual(normalizeLocation({ id: 1, ...located }), located);
});

test('drops coordinates unless the lookup succeeded', () => {
  for (const status of ['not_found', 'error']) {
    assert.deepEqual(normalizeLocation({ lat: 33.4, lon: -112, geocode_status: status }), {
      ...NONE,
      geocode_status: status,
    });
  }
});

test('treats missing or unknown fields as never looked up', () => {
  const unknown = { ...NONE, geocode_status: null };
  assert.deepEqual(normalizeLocation({}), unknown);
  assert.deepEqual(normalizeLocation({ lat: null, lon: null, geocode_status: null }), unknown);
  assert.deepEqual(normalizeLocation({ lat: 33.4, lon: -112, geocode_status: 'later' }), unknown);
});

test('never returns half a location', () => {
  for (const [lat, lon] of [[33.4, null], [null, -112], ['33.4', '-112'], [NaN, -112]]) {
    assert.deepEqual(normalizeLocation({ lat, lon, geocode_status: 'ok' }), { ...NONE, geocode_status: null });
  }
});

test('says "not found" only when a lookup was tried', () => {
  assert.equal(missingLocationLabel('not_found'), 'Location not found');
  assert.equal(missingLocationLabel('error'), 'Location not found');
  assert.equal(missingLocationLabel(null), 'No location for this incident');
});

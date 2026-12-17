import assert from 'node:assert/strict';
import test from 'node:test';
import { formatPlaybackTime, missingAudioMessage, waveformLevels } from './audio.ts';

test('waveformLevels scales the loudest slice to 1', () => {
  const samples = new Float32Array([0, 0, 0.1, -0.1, 0.2, -0.2, 0.05, -0.05]);
  const levels = waveformLevels(samples, 4).map((level) => Number(level.toFixed(3)));
  assert.deepEqual(levels, [0, 0.5, 1, 0.25]);
});

test('waveformLevels covers every sample when slices are uneven', () => {
  const samples = new Float32Array(10);
  samples[9] = 1;
  assert.equal(waveformLevels(samples, 3)[2], 1);
});

test('waveformLevels handles silence and clips shorter than the slice count', () => {
  assert.deepEqual(waveformLevels(new Float32Array(8), 2), [0, 0]);
  assert.deepEqual(waveformLevels(new Float32Array(0), 3), [0, 0, 0]);
  const levels = waveformLevels(new Float32Array([0.5]), 4);
  assert.equal(levels.length, 4);
  assert.ok(levels.every(Number.isFinite));
});

test('formatPlaybackTime', () => {
  assert.equal(formatPlaybackTime(0), '0:00');
  assert.equal(formatPlaybackTime(7.9), '0:07');
  assert.equal(formatPlaybackTime(65), '1:05');
  assert.equal(formatPlaybackTime(Number.NaN), '0:00');
  assert.equal(formatPlaybackTime(Infinity), '0:00');
});

test('missingAudioMessage tells expired clips from ones never saved', () => {
  const now = Date.parse('2026-12-31T00:00:00Z');
  assert.equal(missingAudioMessage('2026-11-30T00:00:00Z', now), 'Audio no longer available');
  assert.equal(missingAudioMessage('2026-12-30T00:00:00Z', now), 'No audio saved for this dispatch');
  assert.equal(missingAudioMessage('garbage', now), 'No audio saved for this dispatch');
});

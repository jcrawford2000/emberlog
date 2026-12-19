import { strict as assert } from 'node:assert';
import test from 'node:test';

import { categoryOfIncident, categoryOfIncidentType, isStagedForPd } from './categories.ts';

test('categorizes exact incident type mappings', () => {
  assert.equal(categoryOfIncidentType('Structure Fire'), 'Fire');
  assert.equal(categoryOfIncidentType('Breathing Problem'), 'EMS');
  assert.equal(categoryOfIncidentType('Traffic Collision'), 'MVC');
  assert.equal(categoryOfIncidentType('Fire Alarm'), 'Alarm');
  assert.equal(categoryOfIncidentType('Public Assist'), 'Service');
});

test('normalizes case and punctuation before exact matching', () => {
  assert.equal(categoryOfIncidentType('  structure-fire  '), 'Fire');
  assert.equal(categoryOfIncidentType('M.V.C.'), 'MVC');
  assert.equal(categoryOfIncidentType('public & assist'), 'Service');
});

test('categorizes common Phoenix-style freeform incident text', () => {
  assert.equal(categoryOfIncidentType('Difficulty breathing'), 'EMS');
  assert.equal(categoryOfIncidentType('Overdose'), 'EMS');
  assert.equal(categoryOfIncidentType('Vehicle rollover'), 'MVC');
  assert.equal(categoryOfIncidentType('Pedestrian struck'), 'MVC');
  assert.equal(categoryOfIncidentType('Smoke investigation'), 'Fire');
  assert.equal(categoryOfIncidentType('Waterflow alarm'), 'Alarm');
  assert.equal(categoryOfIncidentType('Check welfare'), 'Service');
});

test('categorizes every 962 variant as MVC', () => {
  assert.equal(categoryOfIncidentType('962'), 'MVC');
  assert.equal(categoryOfIncidentType('962X'), 'MVC');
  assert.equal(categoryOfIncidentType('962MC'), 'MVC');
  assert.equal(categoryOfIncidentType('962 rollover'), 'MVC');
  assert.equal(categoryOfIncidentType('962 involving pedestrian'), 'MVC');
  assert.equal(categoryOfIncidentType('962 with fire'), 'MVC');
});

test('does not treat other numbers starting with 962 as MVC', () => {
  assert.notEqual(categoryOfIncidentType('9621'), 'MVC');
});

test('categorizes other 9xx-style dispatch codes as EMS', () => {
  assert.equal(categoryOfIncidentType('961'), 'EMS');
  assert.equal(categoryOfIncidentType('961A'), 'EMS');
});

test('falls back to Other for unknown incident types', () => {
  assert.equal(categoryOfIncidentType('Unknown Dispatch Phrase'), 'Other');
  assert.equal(categoryOfIncidentType(''), 'Other');
});

test('violent calls are PD, not EMS', () => {
  assert.equal(categoryOfIncidentType('Assault'), 'PD');
  assert.equal(categoryOfIncidentType('Assualt'), 'PD');
  assert.equal(categoryOfIncidentType('Stabbing'), 'PD');
  assert.equal(categoryOfIncidentType('Shooting'), 'PD');
  assert.equal(categoryOfIncidentType('Gunshot Wound'), 'PD');
  assert.equal(categoryOfIncidentType('gunshot victim'), 'PD');
  assert.equal(categoryOfIncidentType('GSW'), 'PD');
  assert.equal(categoryOfIncidentType('Cutting'), 'EMS');
});

test('a call staged for PD is PD whatever its type', () => {
  const staged = { incident_type: 'Overdose', parsed: { stage_for_pd: true } };
  const plain = { incident_type: 'Overdose', parsed: {} };
  assert.equal(isStagedForPd(staged), true);
  assert.equal(isStagedForPd(plain), false);
  assert.equal(categoryOfIncident(staged), 'PD');
  assert.equal(categoryOfIncident(plain), 'EMS');
  assert.equal(isStagedForPd({ parsed: { stage_for_pd: 'yes' } }), false);
});

test('fence fires are Fire', () => {
  assert.equal(categoryOfIncidentType('Fence fire'), 'Fire');
  assert.equal(categoryOfIncidentType('Fence Fire'), 'Fire');
  assert.equal(categoryOfIncidentType('wooden fence fire'), 'Fire');
});

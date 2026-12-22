import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ageSeconds, explainAdmission, forecastTone, replicaShortfall } from '../src/forecast.ts';

test('known admission reasons are explained, unknown ones shown verbatim', () => {
  assert.match(explainAdmission('abrupt_demand_recovery'), /^Rejected/);
  assert.match(explainAdmission('admitted_by_heuristic_policy'), /^Admitted/);
  assert.equal(explainAdmission('new_guard'), 'Unrecognised admission state: new_guard');
  assert.match(explainAdmission(undefined), /^Unknown/);
});

test('tone separates admitted, available-but-rejected and unavailable', () => {
  assert.equal(forecastTone({ valid: true, available: true }), 'ok');
  assert.equal(forecastTone({ valid: false, available: true }), 'warn');
  assert.equal(forecastTone({ valid: false, available: false }), 'bad');
  assert.equal(forecastTone(null), 'unknown');
});

test('age is unknown for missing or future timestamps', () => {
  assert.equal(ageSeconds(100, 130), 30);
  assert.equal(ageSeconds(0, 130), null);
  assert.equal(ageSeconds(200, 130), null);
  assert.equal(ageSeconds('x', 130), null);
});

test('replica shortfall never invents values', () => {
  assert.equal(replicaShortfall(4, 3), 1);
  assert.equal(replicaShortfall(2, 3), 0);
  assert.equal(replicaShortfall(null, 3), null);
});

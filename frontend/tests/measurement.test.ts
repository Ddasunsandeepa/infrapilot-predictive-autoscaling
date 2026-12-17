import { test } from 'node:test';
import assert from 'node:assert/strict';
import { measurement } from '../src/measurement.ts';

test('zero workload remains a real zero', () => {
  assert.deepEqual(measurement({ value: 0, error: null }), { value: 0, error: null });
});
test('missing and invalid readings stay unknown', () => {
  for (const input of [undefined, null, {}, { value: null }, { value: NaN }, { value: Infinity }, { value: '12' }]) {
    assert.equal(measurement(input).value, null);
    assert.ok(measurement(input).error);
  }
});
test('errored values cannot display as healthy metrics', () => {
  assert.deepEqual(measurement({ value: 42, error: 'Prometheus unavailable' }), {
    value: null, error: 'Prometheus unavailable',
  });
});

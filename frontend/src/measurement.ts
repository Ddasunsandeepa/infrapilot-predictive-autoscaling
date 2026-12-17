export type Measurement = { value: number | null; error: string | null };

export function measurement(raw: unknown): Measurement {
  if (!raw || typeof raw !== 'object' || !('value' in raw)) {
    return { value: null, error: 'Measurement unavailable' };
  }
  const record = raw as { value: unknown; error?: unknown };
  const error = typeof record.error === 'string' ? record.error : null;
  if (error) return { value: null, error };
  if (typeof record.value !== 'number' || !Number.isFinite(record.value)) {
    return { value: null, error: 'Measurement unavailable' };
  }
  return { value: record.value, error: null };
}

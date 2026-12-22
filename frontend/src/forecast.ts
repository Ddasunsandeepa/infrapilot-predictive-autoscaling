export type ForecastLatest = {
  demand_rps?: number | null;
  generated_at?: number | null;
  valid?: boolean;
  available?: boolean;
  admission_reason?: string;
  effective_model?: string | null;
  validation_winner?: string | null;
  model_override?: string | null;
  horizon_seconds?: number | null;
  target_timestamp?: number | null;
  last_error?: string | null;
  source?: string | null;
};

const reasons: Record<string, string> = {
  admitted_by_heuristic_policy: 'Admitted: the forecast passed every guard and may raise the replica target.',
  abrupt_demand_recovery: 'Rejected: demand just fell sharply, so a higher forecast would only hold extra replicas.',
  idle_demand_guard: 'Rejected: recent demand is idle; an idle workload is not scaled up on a forecast alone.',
  outside_training_demand_range: 'Rejected: current demand is outside the range the model was trained on.',
  excessive_uplift: 'Rejected: the forecast exceeds the allowed multiple of current demand.',
  refresh_failed: 'Unavailable: the last forecast refresh failed.',
  unavailable_or_stale: 'Unavailable: no fresh forecast (older than the 45-second freshness limit).',
  not_evaluated: 'Not yet evaluated: the service has not produced a forecast.',
};

/** Plain-language reason; unknown codes are shown verbatim, never guessed. */
export function explainAdmission(reason: unknown): string {
  if (typeof reason !== 'string' || !reason) return 'Unknown: the forecast service did not report an admission state.';
  return reasons[reason] ?? `Unrecognised admission state: ${reason}`;
}

export type Tone = 'ok' | 'warn' | 'bad' | 'unknown';

export function forecastTone(latest: ForecastLatest | null): Tone {
  if (!latest) return 'unknown';
  if (latest.valid === true) return 'ok';
  if (latest.available === true) return 'warn';
  return 'bad';
}

/** Seconds since generation, or null when the timestamp is missing or in the future. */
export function ageSeconds(generatedAt: unknown, nowSeconds: number): number | null {
  if (typeof generatedAt !== 'number' || !Number.isFinite(generatedAt) || generatedAt <= 0) return null;
  const age = nowSeconds - generatedAt;
  return age < 0 ? null : age;
}

/** Desired replicas that are not ready (e.g. Pending/unschedulable), or null if unknown. */
export function replicaShortfall(desired: number | null, ready: number | null): number | null {
  if (desired === null || ready === null) return null;
  return Math.max(0, desired - ready);
}

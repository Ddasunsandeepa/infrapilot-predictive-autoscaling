export type HistoryRow = Record<string, unknown>;
export type Point = { timestamp: number; value: number };

/** Missing samples break a line. Irregular timestamps keep their actual spacing. */
export function segments(rows: HistoryRow[], key: string, maximumGapSeconds = 30): Point[][] {
  const ordered = rows.filter(r => typeof r.timestamp === 'number' && Number.isFinite(r.timestamp))
    .sort((a, b) => Number(a.timestamp) - Number(b.timestamp));
  const result: Point[][] = [];
  let current: Point[] = [];
  for (const row of ordered) {
    const value = row[key];
    if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) {
      if (current.length) result.push(current);
      current = [];
    } else {
      if (current.length && Number(row.timestamp) - current[current.length - 1].timestamp > maximumGapSeconds) {
        result.push(current);
        current = [];
      }
      current.push({ timestamp: Number(row.timestamp), value });
    }
  }
  if (current.length) result.push(current);
  return result;
}

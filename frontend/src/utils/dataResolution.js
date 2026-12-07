/**
 * Resolution the server returns for a chart range. Mirrors RESOLUTION_STEPS in
 * backend/lambdas/get_data/main.py - keep both in sync. Full 1-minute data: Export.
 */
export const RESOLUTION_STEPS = [
  { maxDays: 7, level: '10min' },
  { maxDays: 31, level: '1h' },
  { maxDays: 92, level: '3h' },
  { maxDays: 366, level: '6h' },
  { maxDays: null, level: '1d' },
];

const DAY_MS = 24 * 60 * 60 * 1000;

/** 'YYYY-MM-DD' (or anything Date parses) → level key, or null when the range is unknown. */
export function resolutionFor(startDate, endDate) {
  if (!startDate || !endDate) return null;
  const start = Date.parse(String(startDate).slice(0, 10));
  const end = Date.parse(String(endDate).slice(0, 10));
  if (!Number.isFinite(start) || !Number.isFinite(end)) return null;
  const days = Math.round((end - start) / DAY_MS) + 1;
  const step = RESOLUTION_STEPS.find((s) => s.maxDays === null || days <= s.maxDays);
  return step.level;
}

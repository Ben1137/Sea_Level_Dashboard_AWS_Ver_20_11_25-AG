// When the default range (last 7 days) has no data - the feed is behind, as after the move to AWS
// before the on-prem pull runs - the dashboard moves the range once to the newest data there is.
// `latestRows`: /api/latest -> data: [{ Station, Tab_DateTime }, ...] (one row per station).

const DAY_MS = 24 * 60 * 60 * 1000;

export function newestSample(latestRows) {
  let newest = null;
  for (const r of latestRows || []) {
    const d = r && r.Tab_DateTime ? new Date(r.Tab_DateTime) : null;
    if (d && !Number.isNaN(d.getTime()) && (!newest || d > newest)) newest = d;
  }
  return newest;
}

/** {start, end} ending at the newest sample, or null when there is nothing to move to. */
export function latestRangeIfEmpty(latestRows, currentStart, days = 7) {
  const newest = newestSample(latestRows);
  if (!newest || !(currentStart instanceof Date) || newest >= currentStart) return null;
  const end = new Date(newest);
  return { start: new Date(end.getTime() - (days - 1) * DAY_MS), end };
}

export function formatDayMonthYear(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()}`;
}

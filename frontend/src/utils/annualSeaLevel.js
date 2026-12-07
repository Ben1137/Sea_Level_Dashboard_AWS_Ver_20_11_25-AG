/**
 * Maths for the "מפלס הים בישראל" tab — the same constructions as MAPI's long-term slide
 * (backend/shared/reports.py _plot_long_term): linear trend with its equation, 6th-order polynomial trend and
 * a 19-year trailing moving average (as Excel draws them).
 */

/** Least-squares line through (x, y): { slope, intercept, n }. null with fewer than 2 points. */
export function linearFit(xs, ys) {
  const n = xs.length;
  if (n < 2) return null;
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  let sxy = 0;
  let sxx = 0;
  for (let i = 0; i < n; i += 1) {
    sxy += (xs[i] - mx) * (ys[i] - my);
    sxx += (xs[i] - mx) ** 2;
  }
  if (sxx === 0) return null;
  const slope = sxy / sxx;
  return { slope, intercept: my - slope * mx, n };
}

/** Trailing moving average: value at index i is the mean of points i-window+1 … i (null before that). */
export function trailingMovingAverage(ys, window) {
  return ys.map((_, i) => {
    if (i < window - 1) return null;
    let s = 0;
    for (let j = i - window + 1; j <= i; j += 1) s += ys[j];
    return s / window;
  });
}

/** Solve A·x = b (Gaussian elimination with partial pivoting). */
function solve(A, b) {
  const n = b.length;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let c = 0; c < n; c += 1) {
    let p = c;
    for (let r = c + 1; r < n; r += 1) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    if (Math.abs(M[c][c]) < 1e-14) return null;
    for (let r = c + 1; r < n; r += 1) {
      const f = M[r][c] / M[c][c];
      for (let k = c; k <= n; k += 1) M[r][k] -= f * M[c][k];
    }
  }
  const x = new Array(n).fill(0);
  for (let r = n - 1; r >= 0; r -= 1) {
    let s = M[r][n];
    for (let k = r + 1; k < n; k += 1) s -= M[r][k] * x[k];
    x[r] = s / M[r][r];
  }
  return x;
}

/**
 * Polynomial trend of the given degree. x is centred and scaled to [-1, 1] first, so degree 6 on years
 * (≈ 2000⁶) stays well conditioned. Returns a function year → value, or null.
 */
export function polyTrend(xs, ys, degree = 6) {
  if (xs.length <= degree) return null;
  const lo = Math.min(...xs);
  const hi = Math.max(...xs);
  const c = (lo + hi) / 2;
  const h = (hi - lo) / 2 || 1;
  const u = xs.map((x) => (x - c) / h);
  const m = degree + 1;
  const A = Array.from({ length: m }, () => new Array(m).fill(0));
  const b = new Array(m).fill(0);
  u.forEach((ui, i) => {
    const pw = [1];
    for (let k = 1; k < 2 * m; k += 1) pw.push(pw[k - 1] * ui);
    for (let r = 0; r < m; r += 1) {
      b[r] += pw[r] * ys[i];
      for (let k = 0; k < m; k += 1) A[r][k] += pw[r + k];
    }
  });
  const coef = solve(A, b);
  if (!coef) return null;
  return (x) => {
    const ui = (x - c) / h;
    return coef.reduceRight((acc, a) => acc * ui + a, 0);
  };
}

/** "y = 0.0011x − 2.051" (Excel style). */
export function equationText(fit) {
  if (!fit) return '';
  const sign = fit.intercept < 0 ? '−' : '+';
  return `y = ${fit.slope.toFixed(4)}x ${sign} ${Math.abs(fit.intercept).toFixed(3)}`;
}

/** Points with a value, sorted by year: [{ year, value, status, … }]. */
export function valid(rows) {
  return (rows || []).filter((r) => r && r.value !== null && r.value !== undefined && Number.isFinite(r.value))
    .sort((a, b) => a.year - b.year);
}

/** Trend in mm/year over the rows (optionally only from a first year on). */
export function trendMmPerYear(rows, fromYear = null) {
  const pts = valid(rows).filter((r) => fromYear === null || r.year >= fromYear);
  const fit = linearFit(pts.map((r) => r.year), pts.map((r) => r.value));
  return fit ? { mmPerYear: fit.slope * 1000, from: pts[0].year, to: pts[pts.length - 1].year, n: pts.length } : null;
}

/** One table row per year: { year, med, red, diff } (diff = Red Sea − Mediterranean, as in the workbook). */
export function mergeByYear(med, red) {
  const map = new Map();
  (med || []).forEach((r) => map.set(r.year, { year: r.year, med: r, red: null }));
  (red || []).forEach((r) => {
    const row = map.get(r.year) || { year: r.year, med: null, red: null };
    row.red = r;
    map.set(r.year, row);
  });
  return [...map.values()]
    .map((row) => {
      const m = row.med?.value;
      const rv = row.red?.value;
      const both = Number.isFinite(m) && Number.isFinite(rv);
      return { ...row, diff: both ? rv - m : null };
    })
    .sort((a, b) => a.year - b.year);
}

/** CSV of the merged table (values in metres, 4 decimals). */
export function toCsv(rows, header = ['Year', 'Mediterranean_m', 'Mediterranean_status', 'RedSea_m', 'RedSea_status',
  'RedSea_minus_Mediterranean_m']) {
  const f = (v) => (Number.isFinite(v) ? v.toFixed(4) : '');
  const lines = [header.join(',')];
  rows.forEach((r) => {
    lines.push([r.year, f(r.med?.value), r.med?.status || '', f(r.red?.value), r.red?.status || '', f(r.diff)].join(','));
  });
  return `${lines.join('\n')}\n`;
}

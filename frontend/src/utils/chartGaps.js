/**
 * Break a line where data is missing, instead of drawing a straight segment across the gap.
 * Chart.js leaves a gap only at a point whose y is null (with spanGaps: false), so a null point is
 * inserted wherever two consecutive samples are further apart than `factor` x the typical spacing.
 * points: [{ x: Date|number, y }] sorted by x. Returns a new array.
 */
export function withGapBreaks(points, factor = 3) {
  if (!Array.isArray(points) || points.length < 3) return points;
  const t = (p) => (p.x instanceof Date ? p.x.getTime() : new Date(p.x).getTime());
  const steps = [];
  for (let i = 1; i < points.length; i += 1) {
    const d = t(points[i]) - t(points[i - 1]);
    if (d > 0) steps.push(d);
  }
  if (steps.length === 0) return points;
  steps.sort((a, b) => a - b);
  const typical = steps[Math.floor(steps.length / 2)];
  const limit = typical * factor;
  const out = [points[0]];
  for (let i = 1; i < points.length; i += 1) {
    const prev = t(points[i - 1]);
    if (t(points[i]) - prev > limit) out.push({ x: new Date(prev + typical), y: null, gap: true });
    out.push(points[i]);
  }
  return out;
}

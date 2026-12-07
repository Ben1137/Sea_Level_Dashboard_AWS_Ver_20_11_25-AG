import { resolutionFor } from '../dataResolution';

describe('resolutionFor', () => {
  it.each([
    ['2026-12-07', '2026-12-07', '10min'],
    ['2026-12-01', '2026-12-07', '10min'],
    ['2026-11-30', '2026-12-07', '1h'],
    ['2026-11-07', '2026-12-07', '1h'],
    ['2026-09-07', '2026-12-07', '3h'],
    ['2026-06-07', '2026-12-07', '6h'],
    ['2025-12-07', '2026-12-07', '6h'],
    ['2024-12-07', '2026-12-07', '1d'],
  ])('%s → %s is %s', (start, end, level) => {
    expect(resolutionFor(start, end)).toBe(level);
  });

  it('returns null without a range', () => {
    expect(resolutionFor(null, '2026-12-07')).toBeNull();
    expect(resolutionFor('x', '2026-12-07')).toBeNull();
  });
});

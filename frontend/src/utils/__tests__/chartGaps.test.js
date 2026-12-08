import { withGapBreaks } from '../chartGaps';

const day = 86400000;
const pts = (days) => days.map((d) => ({ x: new Date(Date.UTC(2025, 0, 1) + d * day), y: d }));

describe('withGapBreaks', () => {
  it('leaves continuous data alone', () => {
    const p = pts([0, 1, 2, 3, 4]);
    expect(withGapBreaks(p)).toHaveLength(5);
  });

  it('inserts one null point inside a long gap', () => {
    const out = withGapBreaks(pts([0, 1, 2, 3, 200, 201, 202]));
    expect(out).toHaveLength(8);
    const gap = out.find((p) => p.y === null);
    expect(gap.gap).toBe(true);
    expect(gap.x.getTime()).toBe(Date.UTC(2025, 0, 1) + 4 * day);
  });

  it('ignores short or tiny inputs', () => {
    expect(withGapBreaks([])).toEqual([]);
    expect(withGapBreaks(pts([0, 50]))).toHaveLength(2);
  });
});

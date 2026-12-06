import {
  linearFit, trailingMovingAverage, polyTrend, equationText, trendMmPerYear, mergeByYear, toCsv, valid,
} from '../annualSeaLevel';

// Mediterranean annual means 1958–2025 from "מפלס ממוצע 1958-2024.xlsx" (the published slide says y = 0.0011x − 2.051)
const MED = [0.055, 0.039, 0.133, 0.095, 0.092, 0.157, 0.099, 0.121, 0.11, 0.101, 0.076, 0.077, 0.056, 0.041, 0.03,
  0.055, 0.058, 0.039, 0.0483, 0.02, 0.1036, 0.1345, 0.1236, 0.0591, 0.0391, 0.0282, 0.0836, 0.03, 0.0291, 0.0436,
  0.0282, -0.0255, -0.0155, 0.0155, -0.0073, -0.0055, 0.04, 0.0036, 0.073, 0.0309, 0.082, 0.102, 0.103, 0.121, 0.122,
  0.125, 0.107, 0.131, 0.121, 0.106, 0.083, 0.106, 0.164, 0.121, 0.133, 0.15, 0.133, 0.103, 0.109, 0.078, 0.134, 0.13,
  0.15, 0.148, 0.134, 0.158, 0.183, 0.15];
const YEARS = MED.map((_, i) => 1958 + i);

test('linear trend reproduces the published slide equation', () => {
  const fit = linearFit(YEARS, MED);
  expect(fit.slope).toBeCloseTo(0.0011, 4);
  expect(fit.intercept).toBeCloseTo(-2.051, 1);
  expect(equationText(fit)).toMatch(/^y = 0\.001\d+x − 2\.\d{3}$/);
  expect(linearFit([2000], [0.1])).toBeNull();
});

test('19-year trailing moving average starts at the 19th year', () => {
  const ma = trailingMovingAverage(MED, 19);
  expect(ma.slice(0, 18).every((v) => v === null)).toBe(true);
  expect(ma[18]).toBeCloseTo(MED.slice(0, 19).reduce((a, b) => a + b, 0) / 19, 10);
  expect(ma).toHaveLength(MED.length);
});

test('6th-order polynomial fits an exact polynomial on year values without blowing up', () => {
  const f = (x) => 0.1 + 1e-3 * (x - 1990) - 2e-6 * (x - 1990) ** 2 + 1e-10 * (x - 1990) ** 6;
  const ys = YEARS.map(f);
  const trend = polyTrend(YEARS, ys, 6);
  YEARS.forEach((y) => expect(trend(y)).toBeCloseTo(f(y), 8));
  expect(polyTrend([1, 2, 3], [1, 2, 3], 6)).toBeNull();
});

test('trend in mm/year, whole record and since a year', () => {
  const rows = YEARS.map((year, i) => ({ year, value: MED[i] }));
  expect(trendMmPerYear(rows).mmPerYear).toBeCloseTo(1.1, 0);
  const recent = trendMmPerYear(rows, 1990);
  expect(recent.from).toBe(1990);
  expect(recent.mmPerYear).toBeGreaterThan(3);
});

test('merge by year: difference only where both seas have a value; CSV', () => {
  const med = [{ year: 1964, value: 0.099, status: 'official' }, { year: 1965, value: 0.121, status: 'official' }];
  const red = [{ year: 1965, value: 0.185, status: 'official' }, { year: 2022, value: 0.3, status: 'live' }];
  const rows = mergeByYear(med, red);
  expect(rows.map((r) => r.year)).toEqual([1964, 1965, 2022]);
  expect(rows[0].diff).toBeNull();
  expect(rows[1].diff).toBeCloseTo(0.064, 6);
  const csv = toCsv(rows).trim().split('\n');
  expect(csv[0]).toBe('Year,Mediterranean_m,Mediterranean_status,RedSea_m,RedSea_status,RedSea_minus_Mediterranean_m');
  expect(csv[2]).toBe('1965,0.1210,official,0.1850,official,0.0640');
  expect(csv[3]).toBe('2022,,,0.3000,live,');
});

test('valid drops missing values and sorts', () => {
  expect(valid([{ year: 2, value: 1 }, { year: 1, value: null }, { year: 0, value: 2 }]).map((r) => r.year)).toEqual([0, 2]);
});

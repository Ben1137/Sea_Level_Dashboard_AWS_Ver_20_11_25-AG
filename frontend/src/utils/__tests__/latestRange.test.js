import { latestRangeIfEmpty, newestSample, formatDayMonthYear } from '../latestRange';

const rows = [
  { Station: 'Acre', Tab_DateTime: '2026-12-02T20:03:00' },
  { Station: 'Haifa', Tab_DateTime: '2026-06-18T15:16:00' },   // a silent station must not win
  { Station: 'Ashdod', Tab_DateTime: '2026-12-02T20:06:00' },
  { Station: 'Broken', Tab_DateTime: null },
];

test('newest sample across stations', () => {
  expect(newestSample(rows)).toEqual(new Date('2026-12-02T20:06:00'));
  expect(newestSample([])).toBeNull();
});

test('moves a 7-day range to end at the newest sample when the current range starts after it', () => {
  const r = latestRangeIfEmpty(rows, new Date('2026-12-17T00:00:00'));
  expect(r.end).toEqual(new Date('2026-12-02T20:06:00'));
  expect(formatDayMonthYear(r.start)).toBe('26/11/2026');
});

test('no move when data exists in or after the range, or nothing is known', () => {
  expect(latestRangeIfEmpty(rows, new Date('2026-11-30T00:00:00'))).toBeNull();
  expect(latestRangeIfEmpty([], new Date('2026-12-17T00:00:00'))).toBeNull();
  expect(latestRangeIfEmpty(null, new Date('2026-12-17T00:00:00'))).toBeNull();
});

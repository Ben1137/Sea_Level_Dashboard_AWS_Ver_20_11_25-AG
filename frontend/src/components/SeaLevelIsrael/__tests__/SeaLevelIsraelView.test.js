import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import en from '../../../i18n/en';
import he from '../../../i18n/he';
import ar from '../../../i18n/ar';
import ru from '../../../i18n/ru';
import it from '../../../i18n/it';

jest.mock('react-chartjs-2', () => ({
  Line: ({ data }) => (
    <ul data-testid="chart">{data.datasets.map((d) => <li key={d.label}>{d.label}: {d.data.length}</li>)}</ul>
  ),
}));
jest.mock('../../../services/apiService', () => ({
  __esModule: true,
  default: { getSeaLevelIsrael: jest.fn(), updateAnnualSeaLevel: jest.fn() },
}));
let mockAdmin = false;
jest.mock('../../../auth/AuthProvider', () => ({ useAuth: () => ({ isAdmin: mockAdmin }) }));

import apiService from '../../../services/apiService';
import SeaLevelIsraelView from '../SeaLevelIsraelView';

const row = (year, value, status = 'official', extra = {}) => ({ year, value, status, source: 'mapi_history', ...extra });
const payload = {
  series: {
    mediterranean: Array.from({ length: 68 }, (_, i) => row(1958 + i, 0.05 + 0.0011 * i)),
    red_sea: [row(1965, 0.185), row(2021, 0.316), row(2023, 0.33, 'live', { stations: 'Eilat', source: 'computed' })],
  },
  reference: { psmsl_rlr_reference: { values: [row(1958, 6.983, 'reference')] } },
};

beforeEach(() => {
  mockAdmin = false;
  apiService.getSeaLevelIsrael.mockResolvedValue(payload);
  apiService.updateAnnualSeaLevel.mockReset();
});

test('every language has the tab and all of its texts', () => {
  const keys = (o, p = '') => Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
  const expected = keys(en.israel).sort();
  [he, ar, ru, it].forEach((d) => {
    expect(d.tabs.israel).toBeTruthy();
    expect(keys(d.israel).sort()).toEqual(expected);
  });
});

test('Mediterranean chart with trend, polynomial, 19-year average and zero line; table newest first', async () => {
  render(<SeaLevelIsraelView />);
  expect(await screen.findByTestId('chart')).toBeInTheDocument();
  const chart = screen.getByTestId('chart').textContent;
  expect(chart).toMatch(/Mediterranean: 68/);
  expect(chart).toMatch(/Linear trend \(y = 0\.0011x/);
  expect(chart).toMatch(/Polynomial trend \(6th order\)/);
  expect(chart).toMatch(/19-year moving average: 50/);
  expect(chart).toMatch(/National geodetic zero: 2/);
  const rows = screen.getAllByRole('row');
  expect(rows[1]).toHaveTextContent(/^2025/);
  expect(screen.getByText('Computed')).toBeInTheDocument();       // live Eilat 2023 is marked
  expect(screen.getByText(/Trend 1958–2025: 1\.1 mm\/yr/)).toBeInTheDocument();
  expect(screen.queryByText(/Admin: publish annual values/)).not.toBeInTheDocument();
});

test('switching to the Red Sea and the difference charts', async () => {
  render(<SeaLevelIsraelView />);
  await screen.findByTestId('chart');
  fireEvent.click(screen.getByRole('button', { name: 'Red Sea 1965–2023' }));
  expect(screen.getByTestId('chart').textContent).toMatch(/Red Sea \(Eilat\): 3/);
  fireEvent.click(screen.getByRole('button', { name: 'Red Sea − Mediterranean' }));
  expect(screen.getByTestId('chart').textContent).toMatch(/Red Sea − Mediterranean: 3/);   // 1965, 2021, 2023: years with both seas
});

test('admin recomputes a year from the gauges', async () => {
  mockAdmin = true;
  apiService.updateAnnualSeaLevel.mockResolvedValue({ result: [{ year: 2023, value: 0.33, stored: true }], series: payload });
  render(<SeaLevelIsraelView />);
  await screen.findByText(/Admin: publish annual values/);
  fireEvent.change(screen.getByLabelText('Sea'), { target: { value: 'red' } });
  fireEvent.change(screen.getByLabelText('Year'), { target: { value: '2023' } });
  fireEvent.click(screen.getByRole('button', { name: 'Recompute from gauges' }));
  await waitFor(() => expect(apiService.updateAnnualSeaLevel)
    .toHaveBeenCalledWith({ action: 'recompute', sea: 'red_sea', year: 2023 }));
  expect(await screen.findByText(/2023: 0\.3300 m from the gauges/)).toBeInTheDocument();
});

test('shows an error with retry', async () => {
  apiService.getSeaLevelIsrael.mockRejectedValueOnce(new Error('boom'));
  render(<SeaLevelIsraelView />);
  expect(await screen.findByText(/Could not load the annual sea level: boom/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByTestId('chart')).toBeInTheDocument();
});

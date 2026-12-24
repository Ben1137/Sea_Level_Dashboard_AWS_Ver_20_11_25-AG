/**
 * A dashboard opened with a stored session (page reload, restored tab) must send its very first
 * API calls with the token. Regression: the fetch wrapper was installed in AuthProvider's effect,
 * which React runs after the children's effects -> first calls had no token -> 401 -> no data.
 */
import React, { useEffect } from 'react';
import { render, waitFor } from '@testing-library/react';

const b64url = (o) => btoa(JSON.stringify(o)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const token = `${b64url({ alg: 'none' })}.${b64url({ email: 'benp@mapi.gov.il', exp: Math.floor(Date.now() / 1000) + 3600 })}.sig`;

// session.js binds the native fetch when it is imported: mock it before the auth modules load.
const calls = [];
// plain function, not jest.fn: CRA resets mock implementations before each test (resetMocks)
window.fetch = (input, init = {}) => {
  calls.push({ url: typeof input === 'string' ? input : input.url, headers: new Headers(init.headers) });
  return Promise.resolve(new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }));
};
const { API_BASE_URL } = require('../../config');
const { AuthProvider } = require('../AuthProvider');

test('children that fetch on mount already send the token (stored session)', async () => {
  sessionStorage.setItem('sl_id_token', token);
  sessionStorage.setItem('sl_refresh_token', 'r');
  sessionStorage.setItem('sl_expires_at', String(Date.now() + 3600 * 1000));

  function FetchOnMount() {
    useEffect(() => { fetch(`${API_BASE_URL}/api/stations`); }, []);
    return <div>dashboard</div>;
  }
  render(<AuthProvider><FetchOnMount /></AuthProvider>);

  await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/stations'))).toBe(true));
  const first = calls.find((c) => c.url.endsWith('/api/stations'));
  expect(first.headers.get('Authorization')).toBe(`Bearer ${token}`);
});

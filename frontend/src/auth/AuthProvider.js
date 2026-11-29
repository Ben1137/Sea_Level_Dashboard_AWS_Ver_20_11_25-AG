import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Button, Spinner } from 'react-bootstrap';
import { AUTH, API_BASE_URL } from '../config';
import {
  CALLBACK_PATH, completeLogin, currentUser, getIdToken, installAuthFetch, login, logout, refreshSession,
} from './session';

// Plan defaults until /api/me answers: the most restrictive view (the server enforces it anyway).
const NO_ACCESS = { tier: 'free', dataUntil: null, maxForecastHours: 72 };
const AuthContext = createContext({ user: null, isAdmin: false, access: NO_ACCESS, login: () => {}, logout: () => {} });

// Payment page (premium). Set REACT_APP_UPGRADE_URL; after payment it should return to
// <site>/?upgraded=1 so the page renews the token and picks up the new plan at once.
export const UPGRADE_URL = process.env.REACT_APP_UPGRADE_URL || '';

export const useAuth = () => useContext(AuthContext);

const DEV_USER = { email: 'local-dev', name: 'Local development', groups: [] };

function Centered({ children }) {
  return (
    <div className="d-flex flex-column align-items-center justify-content-center text-center p-4"
         style={{ minHeight: '100vh', background: '#0c1c35', color: '#e8eef7' }}>
      {children}
    </div>
  );
}

function LoginScreen({ error }) {
  return (
    <Centered>
      <img src="/assets/Mapi_Logo2.png" alt="" style={{ height: 64, marginBottom: 24 }}
           onError={(e) => { e.currentTarget.style.display = 'none'; }} />
      <h1 className="h3 mb-2">Sea Level Monitoring Dashboard</h1>
      <p className="mb-4" style={{ maxWidth: 420, opacity: 0.85 }}>
        Sign in with your Google account to view station data.
        <br />
        <span dir="rtl" lang="he">יש להתחבר עם חשבון Google כדי לצפות בנתונים.</span>
        <br />
        <small style={{ opacity: 0.8 }}>
          Free account: data up to midnight and 3-day forecasts. Premium: live data every minute.
        </small>
      </p>
      {error && <div role="alert" className="alert alert-warning py-2" style={{ maxWidth: 420 }}>{error}</div>}
      <Button size="lg" variant="light" onClick={() => login()} aria-label="Sign in with Google">
        Sign in with Google
      </Button>
      <p className="mt-4 small" style={{ opacity: 0.6, maxWidth: 420 }}>
        If you cannot sign in, contact the Israel Mapping Center.
      </p>
    </Centered>
  );
}

export function AuthProvider({ children }) {
  const disabled = AUTH.mode === 'disabled';
  const [user, setUser] = useState(() => (disabled ? DEV_USER : currentUser()));
  const [isAdmin, setIsAdmin] = useState(false);
  const [access, setAccess] = useState(NO_ACCESS);
  const [meVersion, setMeVersion] = useState(0);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(!disabled && window.location.pathname === CALLBACK_PATH);

  const handleUnauthorized = useCallback(() => setUser(null), []);
  useEffect(() => { installAuthFetch(handleUnauthorized); }, [handleUnauthorized]);

  // OAuth callback
  useEffect(() => {
    if (disabled || window.location.pathname !== CALLBACK_PATH) return;
    completeLogin(window.location.search)
      .then((back) => { setUser(currentUser()); window.history.replaceState({}, '', back); })
      .catch((e) => { setError(e.message); window.history.replaceState({}, '', '/'); })
      .finally(() => setBusy(false));
  }, [disabled]);

  // Try a silent refresh when the stored ID token has expired.
  useEffect(() => {
    if (disabled || busy || user || !getIdToken()) return;
    refreshSession().then((ok) => ok && setUser(currentUser()));
  }, [disabled, busy, user]);

  // Back from the payment page (?upgraded=1): renew the token so the new "premium" group is in it.
  useEffect(() => {
    if (disabled || !user) return;
    const q = new URLSearchParams(window.location.search);
    if (!q.has('upgraded')) return;
    q.delete('upgraded');
    const rest = q.toString();
    window.history.replaceState({}, '', window.location.pathname + (rest ? `?${rest}` : ''));
    refreshSession().then(() => setMeVersion((v) => v + 1));
  }, [disabled, user]);

  // Ask the server what this user may do (the server is the authority).
  useEffect(() => {
    if (!user) { setIsAdmin(false); setAccess(NO_ACCESS); return; }
    let cancelled = false;
    fetch(`${API_BASE_URL}/api/me`)
      .then((r) => (r.ok ? r.json() : null))
      .then((me) => {
        if (cancelled) return;
        setIsAdmin(Boolean(me?.is_admin));
        setAccess(me ? {
          tier: me.tier || 'free',
          dataUntil: me.data_until || null,
          maxForecastHours: me.max_forecast_hours || 72,
        } : NO_ACCESS);
      })
      .catch(() => { if (!cancelled) { setIsAdmin(false); setAccess(NO_ACCESS); } });
    return () => { cancelled = true; };
  }, [user, meVersion]);

  const value = useMemo(() => ({
    user, isAdmin, access, login: () => login(), logout: disabled ? () => {} : logout, authDisabled: disabled,
  }), [user, isAdmin, access, disabled]);

  if (busy) {
    return <Centered><Spinner animation="border" role="status" /><p className="mt-3">Signing you in…</p></Centered>;
  }
  if (!user) return <LoginScreen error={error} />;
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function UserMenu() {
  const { user, isAdmin, access, logout: doLogout, authDisabled } = useAuth();
  if (!user) return null;
  return (
    // right padding: keep clear of the fixed accessibility button in the corner
    <div className="d-flex align-items-center gap-2 small" style={{ color: '#e8eef7', paddingRight: 56 }}>
      {isAdmin && <span className="badge bg-warning text-dark" title="Calibration tools enabled">Admin</span>}
      {!isAdmin && !authDisabled && access.tier === 'premium' && (
        <span className="badge bg-success" title="Live data, updated every minute">Premium</span>
      )}
      {!isAdmin && !authDisabled && access.tier === 'free' && (
        <>
          <span className="badge bg-secondary" title="Data up to today 00:00, forecasts up to 3 days">Free</span>
          {UPGRADE_URL && (
            <Button size="sm" variant="success" href={UPGRADE_URL} title="Live data every minute">
              Upgrade
            </Button>
          )}
        </>
      )}
      <span className="d-none d-md-inline text-truncate" style={{ maxWidth: 180 }} title={user.email}>{user.email}</span>
      {!authDisabled && (
        <Button size="sm" variant="outline-light" onClick={doLogout}>Sign out</Button>
      )}
    </div>
  );
}

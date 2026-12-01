import React, { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Col, Form, Row, Spinner, Table } from 'react-bootstrap';
import apiService from '../../services/apiService';

/**
 * User plans (admin only — the API enforces it).
 *
 * Free = every signed-in Google account (data up to today 00:00, forecasts up to 3 days).
 * Premium = member of the Cognito group "premium" (live data). Normally set by the payment system;
 * here an admin can grant or remove it by hand. The user sees the change at their next token renewal
 * (within an hour, or at once after signing out and in).
 */
const PlansPanel = () => {
  const [email, setEmail] = useState('');
  const [users, setUsers] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const res = await apiService.listPremiumUsers();
      setUsers(res?.premium || []);
    } catch (e) {
      setError(e.data?.detail || e.message);
      setUsers([]);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const setPlan = async (address, plan) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await apiService.setUserPlan(address.trim(), plan);
      setMessage(`${address.trim()} is now on the ${plan} plan (takes effect at their next sign-in or within an hour).`);
      setEmail('');
      await load();
    } catch (e) {
      setError(e.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="p-2" style={{ color: '#e8eef7' }}>
      <h6 className="mb-1">User plans</h6>
      <p className="small mb-3" style={{ opacity: 0.8 }}>
        Free: data up to today 00:00, forecasts up to 3 days. Premium: live data, forecasts up to 3 days.
        Admins (set in the deployment): everything. Payments switch premium on and off automatically; use this
        for manual changes. The user must have signed in once.
      </p>
      <Row className="g-2 align-items-end mb-3">
        <Col xs={12} md={6}>
          <Form.Label className="small mb-1">Google account e-mail</Form.Label>
          <Form.Control size="sm" type="email" value={email} placeholder="name@gmail.com"
                        onChange={(e) => setEmail(e.target.value)} />
        </Col>
        <Col xs="auto">
          <Button size="sm" variant="success" disabled={busy || !email.includes('@')}
                  onClick={() => setPlan(email, 'premium')}>Make premium</Button>
        </Col>
        <Col xs="auto">
          <Button size="sm" variant="outline-light" disabled={busy || !email.includes('@')}
                  onClick={() => setPlan(email, 'free')}>Back to free</Button>
        </Col>
        {busy && <Col xs="auto"><Spinner size="sm" animation="border" /></Col>}
      </Row>
      {message && <Alert variant="success" className="py-1 small">{message}</Alert>}
      {error && <Alert variant="warning" className="py-1 small">{error}</Alert>}
      <h6 className="mt-3 mb-2 small">Premium users</h6>
      {users === null ? <Spinner size="sm" animation="border" /> : (
        <Table size="sm" variant="dark" striped className="small mb-0">
          <thead><tr><th>E-mail</th><th>Changed</th><th /></tr></thead>
          <tbody>
            {users.length === 0 && <tr><td colSpan={3} style={{ opacity: 0.7 }}>No premium users yet.</td></tr>}
            {users.map((u) => (
              <tr key={u.email}>
                <td>{u.email}</td>
                <td>{String(u.since || '').slice(0, 10)}</td>
                <td className="text-end">
                  <Button size="sm" variant="link" className="p-0" disabled={busy}
                          onClick={() => setPlan(u.email, 'free')}>Remove</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </div>
  );
};

export default PlansPanel;

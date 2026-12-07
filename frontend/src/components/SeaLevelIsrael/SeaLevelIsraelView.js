import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Badge, Button, ButtonGroup, Col, Form, Row, Spinner, Table } from 'react-bootstrap';
import {
  Chart as ChartJS, LinearScale, PointElement, LineElement, Tooltip, Legend, Filler,
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import apiService from '../../services/apiService';
import { useI18n } from '../../i18n';
import { useAuth } from '../../auth/AuthProvider';
import { NativeScale, useUiScale } from '../../utils/uiScale';
import {
  linearFit, trailingMovingAverage, polyTrend, equationText, trendMmPerYear, mergeByYear, toCsv, valid,
} from '../../utils/annualSeaLevel';

ChartJS.register(LinearScale, PointElement, LineElement, Tooltip, Legend, Filler);

/**
 * "מפלס הים בישראל" — annual mean sea level relative to the national geodetic zero.
 *
 * Mediterranean 1958– (national mean, Eilat excluded) and Red Sea / Eilat 1965–, from the table
 * "Annual_Sea_Level". Complete years after the last published one are computed from the gauges by the API
 * ("live", hollow points) until an admin approves them. Admins edit values here (set / approve / recompute /
 * delete); every change is audited on the server.
 */
const COLORS = {
  med: '#4dabf5', red: '#f87171', diff: '#c084fc', trend: '#22c55e', poly: '#94a3b8', ma: '#cbd5e1', zero: '#e0702f',
};
const SEA_KEYS = { med: 'mediterranean', red: 'red_sea' };
const STATUS_BG = { official: 'success', provisional: 'warning', live: 'info', reference: 'secondary' };

const fmt = (v, d = 3) => (Number.isFinite(v) ? v.toFixed(d) : '—');

function seriesDatasets(rows, label, color, t, { trend = true, poly = false, ma = false } = {}) {
  const pts = valid(rows);
  const xs = pts.map((r) => r.year);
  const ys = pts.map((r) => r.value);
  const hollow = (r) => r.status === 'live' || r.status === 'provisional';
  const sets = [{
    label,
    data: pts.map((r) => ({ x: r.year, y: r.value, status: r.status })),
    borderColor: color,
    backgroundColor: color,
    pointBackgroundColor: pts.map((r) => (hollow(r) ? 'transparent' : color)),
    pointBorderColor: color,
    pointRadius: 3.5,
    pointHoverRadius: 6,
    borderWidth: 2.4,
    tension: 0.35,
    order: 1,
  }];
  const fit = trend ? linearFit(xs, ys) : null;
  if (fit) {
    sets.push({
      label: `${t('israel.linearTrend')} (${equationText(fit)})`,
      data: [xs[0], xs[xs.length - 1]].map((x) => ({ x, y: fit.slope * x + fit.intercept })),
      borderColor: COLORS.trend, borderDash: [3, 4], borderWidth: 2, pointRadius: 0, order: 3,
    });
  }
  const pf = poly ? polyTrend(xs, ys, 6) : null;
  if (pf) {
    const fine = [];
    for (let x = xs[0]; x <= xs[xs.length - 1] + 1e-9; x += 0.25) fine.push({ x, y: pf(x) });
    sets.push({ label: t('israel.poly6'), data: fine, borderColor: COLORS.poly, borderDash: [2, 3], borderWidth: 1.8,
      pointRadius: 0, order: 4 });
  }
  if (ma && pts.length >= 19) {
    const avg = trailingMovingAverage(ys, 19);
    sets.push({ label: t('israel.ma19'), data: xs.map((x, i) => ({ x, y: avg[i] })).filter((p) => p.y !== null),
      borderColor: COLORS.ma, borderDash: [6, 4], borderWidth: 1.8, pointRadius: 0, order: 4 });
  }
  return sets;
}

const SeaLevelIsraelView = () => {
  const { t, dir } = useI18n();
  const { isAdmin } = useAuth();
  const uiScale = useUiScale();
  const fs = (n) => n * uiScale;

  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [chart, setChart] = useState('med');
  const [overlays, setOverlays] = useState({ trend: true, poly: true, ma: true });
  const [showRef, setShowRef] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setData(await apiService.getSeaLevelIsrael());
    } catch (e) {
      setError(e.data?.detail || e.message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const med = useMemo(() => data?.series?.mediterranean || [], [data]);
  const red = useMemo(() => data?.series?.red_sea || [], [data]);
  const ref = useMemo(() => data?.reference?.psmsl_rlr_reference?.values || [], [data]);
  const merged = useMemo(() => mergeByYear(med, red), [med, red]);
  const diffRows = useMemo(() => merged.filter((r) => r.diff !== null)
    .map((r) => ({ year: r.year, value: r.diff, status: [r.med.status, r.red.status].includes('live') ? 'live' : 'official' })),
  [merged]);
  const refByYear = useMemo(() => new Map(ref.map((r) => [r.year, r])), [ref]);

  const span = (rows) => {
    const v = valid(rows);
    return v.length ? { from: v[0].year, to: v[v.length - 1].year } : { from: '', to: '' };
  };

  const chartData = useMemo(() => {
    if (!data) return { datasets: [] };
    let sets = [];
    if (chart === 'med') sets = seriesDatasets(med, t('israel.med'), COLORS.med, t, overlays);
    if (chart === 'red') sets = seriesDatasets(red, t('israel.red'), COLORS.red, t, overlays);
    if (chart === 'both') {
      sets = [...seriesDatasets(med, t('israel.med'), COLORS.med, t, { trend: overlays.trend }),
        ...seriesDatasets(red, t('israel.red'), COLORS.red, t, { trend: overlays.trend })];
    }
    if (chart === 'diff') sets = seriesDatasets(diffRows, t('israel.diff'), COLORS.diff, t, { trend: overlays.trend });
    const xs = sets.flatMap((s) => s.data.map((p) => p.x));
    if (xs.length && chart !== 'diff') {
      sets.push({ label: t('israel.zero'), data: [{ x: Math.min(...xs) - 1, y: 0 }, { x: Math.max(...xs), y: 0 }],
        borderColor: COLORS.zero, borderWidth: 2, pointRadius: 0, order: 5 });
    }
    return { datasets: sets };
  }, [data, chart, med, red, diffRows, overlays, t]);

  const options = useMemo(() => ({
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    parsing: false,
    interaction: { mode: 'nearest', intersect: false },
    plugins: {
      legend: { position: 'bottom', rtl: dir === 'rtl', labels: { color: '#cbd5e1', font: { size: fs(12) }, boxWidth: fs(18) } },
      tooltip: {
        rtl: dir === 'rtl',
        titleFont: { size: fs(12) },
        bodyFont: { size: fs(12) },
        callbacks: {
          title: (items) => (items.length ? String(Math.round(items[0].parsed.x)) : ''),
          label: (ctx) => {
            const s = ctx.raw?.status;
            return `${ctx.dataset.label}: ${fmt(ctx.parsed.y)} m${s && s !== 'official' ? ` · ${t(`israel.status.${s}`)}` : ''}`;
          },
        },
      },
    },
    scales: {
      x: {
        type: 'linear',
        reverse: false,
        ticks: { stepSize: 5, color: '#94a3b8', font: { size: fs(11) }, callback: (v) => String(v) },
        title: { display: true, text: t('israel.yearAxis'), color: '#94a3b8', font: { size: fs(12) } },
        grid: { color: 'rgba(255,255,255,0.06)' },
      },
      y: {
        position: 'right',             // as on MAPI's long-term slide
        ticks: { color: '#94a3b8', font: { size: fs(11) }, callback: (v) => Number(v).toFixed(3) },
        title: { display: true, text: t('israel.levelAxis'), color: '#94a3b8', font: { size: fs(12) } },
        grid: { color: 'rgba(255,255,255,0.08)' },
      },
    },
  }), [dir, t, uiScale]); // eslint-disable-line react-hooks/exhaustive-deps

  const summary = (rows) => {
    const all = trendMmPerYear(rows);
    const v = valid(rows);
    const last = v[v.length - 1];
    const recent = last ? trendMmPerYear(rows, last.year - 29) : null;
    return { all, recent, last };
  };
  const chartRows = chart === 'red' ? red : chart === 'diff' ? diffRows : med;
  const sum = summary(chartRows);

  const downloadCsv = () => {
    const blob = new Blob([`\uFEFF${toCsv(merged)}`], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'sea_level_israel_annual.csv';
    a.click();
    URL.revokeObjectURL(a.href);
  };

  if (error && !data) {
    return (
      <Alert variant="danger" className="small">
        {t('israel.error')}: {error} <Button size="sm" variant="outline-light" className="ms-2" onClick={load}>{t('israel.retry')}</Button>
      </Alert>
    );
  }
  if (!data) {
    return <div className="text-center p-5"><Spinner animation="border" variant="primary" /><p className="mt-2">{t('israel.loading')}</p></div>;
  }

  const medSpan = span(med);
  const redSpan = span(red);
  const charts = [
    ['med', t('israel.chartMed', medSpan)], ['red', t('israel.chartRed', redSpan)],
    ['both', t('israel.chartBoth')], ['diff', t('israel.chartDiff')],
  ];

  return (
    <div className="p-1">
      <div className="d-flex flex-wrap align-items-baseline gap-2 mb-2">
        <h5 className="mb-0" style={{ color: '#e2e8f0' }}>{t('israel.title')}</h5>
        <span className="small" style={{ color: '#8FA3BD' }}>{t('israel.subtitle')}</span>
      </div>

      <div className="d-flex flex-wrap gap-2 align-items-center mb-2">
        <ButtonGroup size="sm" aria-label={t('israel.title')}>
          {charts.map(([key, label]) => (
            <Button key={key} variant={chart === key ? 'primary' : 'outline-primary'} onClick={() => setChart(key)}
                    aria-pressed={chart === key}>{label}</Button>
          ))}
        </ButtonGroup>
        {['trend', ...(chart === 'med' || chart === 'red' ? ['poly', 'ma'] : [])].map((k) => (
          <Form.Check key={k} inline type="switch" id={`israel-${k}`} className="small mb-0"
                      label={t({ trend: 'israel.linearTrend', poly: 'israel.poly6', ma: 'israel.ma19' }[k])}
                      checked={overlays[k]} onChange={(e) => setOverlays((o) => ({ ...o, [k]: e.target.checked }))} />
        ))}
      </div>

      <div className="d-flex flex-wrap gap-2 mb-2 small">
        {sum.all && <Badge bg="dark" className="fw-normal p-2">{t('israel.trend', { from: sum.all.from, to: sum.all.to, v: sum.all.mmPerYear.toFixed(1) })}</Badge>}
        {sum.recent && sum.recent.from !== sum.all?.from && (
          <Badge bg="dark" className="fw-normal p-2">{t('israel.trend', { from: sum.recent.from, to: sum.recent.to, v: sum.recent.mmPerYear.toFixed(1) })}</Badge>
        )}
        {sum.last && <Badge bg="dark" className="fw-normal p-2">{t('israel.latest', { year: sum.last.year, v: fmt(sum.last.value) })}</Badge>}
      </div>

      <div style={{ height: 'clamp(320px, 52vh, 620px)' }} dir="ltr">
        <NativeScale>
          <Line data={chartData} options={options} />
        </NativeScale>
      </div>
      <p className="small mt-1 mb-3" style={{ color: '#8FA3BD' }}>{t('israel.hollowNote')}</p>

      {isAdmin && <AnnualAdminPanel med={med} red={red} onChanged={setData} />}

      <div className="d-flex flex-wrap align-items-center gap-2 mb-2">
        <h6 className="mb-0" style={{ color: '#e2e8f0' }}>{t('israel.table')}</h6>
        <Button size="sm" variant="outline-light" onClick={downloadCsv}>{t('israel.download')}</Button>
        <Form.Check type="switch" id="israel-ref" className="small mb-0" label={t('israel.showReference')}
                    checked={showRef} onChange={(e) => setShowRef(e.target.checked)} />
      </div>
      {showRef && <p className="small" style={{ color: '#8FA3BD' }}>{t('israel.referenceNote')}</p>}
      <div style={{ maxHeight: 'clamp(260px, 45vh, 560px)', overflowY: 'auto' }}>
        <Table size="sm" variant="dark" striped hover className="small align-middle mb-0">
          <thead style={{ position: 'sticky', top: 0, zIndex: 1 }}>
            <tr>
              <th>{t('israel.year')}</th><th>{t('israel.med')} (m)</th><th>{t('israel.red')} (m)</th>
              <th>{t('israel.diff')} (m)</th>{showRef && <th>{t('israel.referenceColumn')}</th>}
            </tr>
          </thead>
          <tbody>
            {[...merged].reverse().map((r) => (
              <tr key={r.year}>
                <td>{r.year}</td>
                <ValueCell row={r.med} t={t} />
                <ValueCell row={r.red} t={t} />
                <td>{fmt(r.diff)}</td>
                {showRef && <td>{fmt(refByYear.get(r.year)?.value, 4)}</td>}
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
    </div>
  );
};

function ValueCell({ row, t }) {
  if (!row || !Number.isFinite(row.value)) return <td>—</td>;
  const title = [row.stations && `${t('israel.stations')}: ${row.stations}`, row.notes,
    Number.isFinite(row.computed) && row.computed !== row.value && `${t('israel.admin.computed')}: ${fmt(row.computed, 4)} m`]
    .filter(Boolean).join('\n');
  return (
    <td title={title || undefined}>
      {fmt(row.value, row.value !== null && Math.abs(row.value * 1000 - Math.round(row.value * 1000)) > 1e-9 ? 4 : 3)}
      {row.status !== 'official' && (
        <Badge bg={STATUS_BG[row.status] || 'secondary'} text="dark" className="ms-1 fw-normal">{t(`israel.status.${row.status}`)}</Badge>
      )}
    </td>
  );
}

/** Admin: type / approve / recompute / delete one year of one sea. The API enforces admin and audits each change. */
function AnnualAdminPanel({ med, red, onChanged }) {
  const { t } = useI18n();
  const [sea, setSea] = useState('med');
  const [year, setYear] = useState(new Date().getFullYear() - 1);
  const [value, setValue] = useState('');
  const [status, setStatus] = useState('official');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  const current = (sea === 'med' ? med : red).find((r) => r.year === Number(year));
  useEffect(() => {
    setValue(current && Number.isFinite(current.value) ? String(current.value) : '');
  }, [sea, year]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (action, extra = {}) => {
    if (action === 'delete' && !window.confirm(t('israel.admin.confirmDelete', { sea: t(`israel.${sea}`), year }))) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiService.updateAnnualSeaLevel({ action, sea: SEA_KEYS[sea], year: Number(year), ...extra });
      if (res?.series) onChanged(res.series);
      const r = Array.isArray(res?.result) ? res.result[0] : res?.result;
      setMessage(action === 'recompute'
        ? (r?.value !== null && r?.value !== undefined
          ? t('israel.admin.recomputed', { year, v: fmt(r.value, 4), kept: r.kept_official ? t('israel.admin.keptOfficial') : '' })
          : t('israel.admin.noData', { year }))
        : t('israel.admin.saved'));
    } catch (e) {
      setError(e.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-3 p-2" style={{ border: '1px solid #2a4a7c', borderRadius: 6, background: 'rgba(19,41,75,0.5)' }}>
      <div className="small mb-2" style={{ color: '#fbbf24' }}>{t('israel.admin.title')}</div>
      <Form onSubmit={(e) => { e.preventDefault(); run('set', { value: Number(value), status, note }); }}>
        <Row className="g-2 align-items-end">
          <Col xs={6} md="auto">
            <Form.Label htmlFor="ia-sea" className="small mb-1">{t('israel.admin.sea')}</Form.Label>
            <Form.Select id="ia-sea" size="sm" value={sea} onChange={(e) => setSea(e.target.value)}>
              <option value="med">{t('israel.med')}</option>
              <option value="red">{t('israel.red')}</option>
            </Form.Select>
          </Col>
          <Col xs={6} md="auto">
            <Form.Label htmlFor="ia-year" className="small mb-1">{t('israel.year')}</Form.Label>
            <Form.Control id="ia-year" size="sm" type="number" min={1900} max={new Date().getFullYear()} value={year}
                          onChange={(e) => setYear(e.target.value)} style={{ width: 100 }} />
          </Col>
          <Col xs={6} md="auto">
            <Form.Label htmlFor="ia-value" className="small mb-1">{t('israel.admin.value')}</Form.Label>
            <Form.Control id="ia-value" size="sm" type="number" step="0.0001" min={-2} max={2} value={value}
                          onChange={(e) => setValue(e.target.value)} style={{ width: 110 }} required />
          </Col>
          <Col xs={6} md="auto">
            <Form.Label htmlFor="ia-status" className="small mb-1">{t('israel.admin.status')}</Form.Label>
            <Form.Select id="ia-status" size="sm" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="official">{t('israel.status.official')}</option>
              <option value="provisional">{t('israel.status.provisional')}</option>
            </Form.Select>
          </Col>
          <Col xs={12} md>
            <Form.Label htmlFor="ia-note" className="small mb-1">{t('israel.admin.note')}</Form.Label>
            <Form.Control id="ia-note" size="sm" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </Col>
          <Col xs={12} md="auto" className="d-flex flex-wrap gap-1">
            <Button type="submit" size="sm" variant="primary" disabled={busy || value === ''}>{t('israel.admin.save')}</Button>
            <Button size="sm" variant="outline-success" disabled={busy} onClick={() => run('approve')}>{t('israel.admin.approve')}</Button>
            <Button size="sm" variant="outline-info" disabled={busy} onClick={() => run('recompute')}>{t('israel.admin.recompute')}</Button>
            <Button size="sm" variant="outline-danger" disabled={busy || !current || current.status === 'live'}
                    onClick={() => run('delete')}>{t('israel.admin.delete')}</Button>
          </Col>
        </Row>
      </Form>
      {current && (
        <div className="small mt-2" style={{ color: '#8FA3BD' }}>
          {t('israel.admin.currentValue', { v: fmt(current.value, 4), s: t(`israel.status.${current.status}`) })}
          {Number.isFinite(current.computed) && ` · ${t('israel.admin.computed')}: ${fmt(current.computed, 4)} m`}
          {current.stations && ` · ${t('israel.stations')}: ${current.stations}`}
          {current.updated_by && ` · ${current.updated_by}`}
        </div>
      )}
      {busy && <Spinner animation="border" size="sm" className="mt-2" />}
      {message && <Alert variant="info" className="py-1 px-2 small mt-2 mb-0">{message}</Alert>}
      {error && <Alert variant="danger" className="py-1 px-2 small mt-2 mb-0" role="alert">{error}</Alert>}
    </div>
  );
}

export default SeaLevelIsraelView;

import React, { useState } from 'react';
import { Card, Form, Button, ButtonGroup, Offcanvas, Row, Col } from 'react-bootstrap';
import DateRangePicker from '../DateRangePicker';
import OffsetInput from './OffsetInput';
import DriftPanel from './DriftPanel';
import CustomDropdown from '../CustomDropdown';
import CalibrationTable from './CalibrationTable';
import { useAuth, UPGRADE_URL } from '../../auth/AuthProvider';
import { vh } from '../../utils/uiScale';
import { useI18n } from '../../i18n';

const FORECAST_OPTIONS = [[24, 'h24'], [48, 'h48'], [72, 'h72'], [168, 'week1'], [336, 'weeks2']];

const fmtCutoff = (iso) => {
  const [d, t] = String(iso).split('T');
  const [y, m, day] = d.split('-');
  return `${day}/${m}/${y} ${t || '00:00'}`;
};

const tiny = { fontSize: '0.7rem' };

/** Hydras-style point editor: select on the graph or in the table, then delete / interpolate / restore. */
const PointEditor = ({ cal, onOpenTable }) => {
  const n = cal.selection.size;
  const s = cal.samples;
  return (
    <div className="mb-2 p-2" style={{ border: '1px solid #2a3f5f', borderRadius: 4 }}>
      <div className="d-flex justify-content-between align-items-center mb-1">
        <span className="small" style={{ color: '#00ff99', fontWeight: 600 }}>Point editor</span>
        <small style={{ ...tiny, color: '#8FA3BD' }} aria-live="polite">
          {cal.isLoadingSamples ? 'loading samples…'
            : s ? `${s.count.toLocaleString()} samples · ${s.deleted} deleted · ${s.corrected} corrected` : ''}
        </small>
      </div>
      {cal.samplesNote && <small className="d-block text-warning mb-1" style={tiny}>{cal.samplesNote}</small>}
      <Button
        variant={cal.selectMode ? 'warning' : 'outline-warning'}
        size="sm" className="w-100 mb-1" style={{ fontSize: '0.75rem' }}
        aria-pressed={cal.selectMode}
        disabled={!s}
        onClick={() => cal.setSelectMode(!cal.selectMode)}
      >
        {cal.selectMode ? '✏️ Selecting on graph — click to stop' : '✏️ Select points on graph'}
      </Button>
      {cal.selectMode && (
        <small className="d-block mb-1" style={{ ...tiny, color: '#8FA3BD' }}>
          Drag a box around points · click one point · Shift adds · Ctrl/⌘ toggles. Mouse-wheel still zooms.
        </small>
      )}
      <div className="d-flex align-items-center gap-1 mb-1 flex-wrap">
        <small style={tiny}><strong>{n.toLocaleString()}</strong> selected</small>
        <Button variant="link" size="sm" className="p-0 ms-auto" style={tiny} disabled={!n} onClick={cal.clearSelection}>Clear</Button>
        <Button variant="link" size="sm" className="p-0 ms-2" style={tiny} disabled={!n} onClick={cal.fitWindowToSelection}
                title="Set the correction window to the first and last selected sample">Fit window</Button>
      </div>
      <ButtonGroup size="sm" className="w-100 mb-1" aria-label="Actions on the selected points">
        <Button variant="outline-danger" style={tiny} disabled={!n || cal.isLoadingPreview}
                onClick={() => cal.previewAs('delete')} title="Leave the selected samples out of the validated series">
          🗑 Delete
        </Button>
        <Button variant="outline-info" style={tiny} disabled={!n || cal.isLoadingPreview}
                onClick={() => cal.previewAs('interpolate')} title="Straight line between the nearest good samples">
          〰 Interpolate
        </Button>
        <Button variant="outline-light" style={tiny} disabled={!n || cal.isLoadingPreview}
                onClick={() => cal.previewAs('restore')} title="Back to the original logger value">
          ↩ Restore
        </Button>
      </ButtonGroup>
      <small className="d-block mb-1" style={{ ...tiny, color: '#8FA3BD' }}>
        {n ? 'Offset / relative corrections below also apply to the selection only.'
          : 'No selection: corrections apply to the whole window.'}
      </small>
      <Button variant="outline-secondary" size="sm" className="w-100" style={{ fontSize: '0.75rem' }}
              disabled={!s} onClick={onOpenTable}>
        🧾 Table view{cal.editCount ? ` · ${cal.editCount} typed` : ''}
      </Button>
    </div>
  );
};

const DashboardFilters = ({
  filters,
  stations,
  selectedStations,
  favorites,
  addFavorite,
  removeFavorite,
  isFavorite,
  onFilterChange,
  onDateRangeChange,
  onStationChange,
  onModelChange,
  onExportGraph,
  onExportData,
  onExportCsv,
  isMobile,
  filtersOpen,
  setFiltersOpen,
  calibrationHook,
  selectedPoints,
  onExportRawCsv,
  exporting = false,
}) => {
  const [showTable, setShowTable] = useState(false);
  const { access } = useAuth();
  const { t, stationName, locale } = useI18n();
  const shortDate = (d) => (d instanceof Date ? d : new Date(d)).toLocaleDateString(locale, { day: '2-digit', month: '2-digit' });
  const summary = [
    selectedStations.map(stationName).join(', '),
    filters.startDate && filters.endDate ? `${shortDate(filters.startDate)}–${shortDate(filters.endDate)}` : '',
  ].filter(Boolean).join(' · ');
  const maxHours = access?.maxForecastHours || 72;
  const forecastOptions = FORECAST_OPTIONS.filter(([h]) => h <= maxHours);
  const forecastValue = Math.min(filters.forecastHours, maxHours);
  const body = (
          <Card className="filters-card h-100">
            <Card.Body className="p-2" style={isMobile ? undefined : { maxHeight: vh(90), overflowY: 'auto' }}>
              {!isMobile && <h6 className="mb-2">{t('filters.filters')}</h6>}

              {/* Date Range */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.dateRange')}</Form.Label>
                <DateRangePicker
                  startDate={filters.startDate}
                  endDate={filters.endDate}
                  onChange={onDateRangeChange}
                />
                {access?.tier === 'free' && access.dataUntil && (
                  <small className="d-block mt-1" style={{ fontSize: '0.7rem', color: '#ffc107' }}>
                    {t('filters.freePlan', { date: fmtCutoff(access.dataUntil) })}{' '}
                    {UPGRADE_URL
                      ? <a href={UPGRADE_URL} style={{ color: '#7ee2a8' }}>{t('filters.upgradeLive')}</a>
                      : t('filters.premiumLive')}
                  </small>
                )}
              </Form.Group>

              {/* Stations */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.stations', { n: selectedStations.length })}</Form.Label>
                {stations.map(station => (
                  <div key={station} className="station-row d-flex align-items-center">
                    <Form.Check
                      type="checkbox"
                      id={`station-${station.replace(/\s+/g, '-').toLowerCase()}`}
                      label={stationName(station)}
                      checked={selectedStations.includes(station)}
                      onChange={() => onStationChange(station)}
                      disabled={!selectedStations.includes(station) && selectedStations.length >= 3 && station !== 'All Stations'}
                      className="flex-grow-1"
                    />
                    {station !== 'All Stations' && (
                      <Button
                        variant="link"
                        size="sm"
                        className="p-0 ms-2"
                        onClick={() => isFavorite(station) ? removeFavorite(station) : addFavorite(station)}
                        title={isFavorite(station) ? t('filters.removeFavorite') : t('filters.addFavorite')}
                        aria-label={isFavorite(station) ? t('filters.removeFavorite') : t('filters.addFavorite')}
                      >
                        {isFavorite(station) ? '⭐' : '☆'}
                      </Button>
                    )}
                  </div>
                ))}
                <small className="text-muted" style={{ fontSize: '0.7rem' }}>{t('filters.selectUpTo3')}</small>
                {favorites.length > 0 && (
                  <div className="mt-1">
                    <small className="text-info" style={{ fontSize: '0.7rem' }}>{t('filters.favorites')}: {favorites.map(stationName).join(', ')}</small>
                  </div>
                )}
              </Form.Group>

              {/* Data Type */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.dataType')}</Form.Label>
                <CustomDropdown
                  value={filters.dataType}
                  onChange={(value) => onFilterChange('dataType', value)}
                  options={[
                    { value: 'default', label: t('filters.dataDefault') },
                    { value: 'tides', label: t('filters.dataTides') }
                  ]}
                />
              </Form.Group>

              {/* Trendline Period */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.trendline')}</Form.Label>
                <CustomDropdown
                  value={filters.trendline}
                  onChange={(value) => onFilterChange('trendline', value)}
                  options={[
                    { value: 'none', label: t('filters.none') },
                    { value: '7d', label: t('filters.d7') },
                    { value: '30d', label: t('filters.d30') },
                    { value: '90d', label: t('filters.d90') },
                    { value: '1y', label: t('filters.y1') },
                    { value: 'last_decade', label: t('filters.lastDecade') },
                    { value: 'last_two_decades', label: t('filters.lastTwoDecades') },
                    { value: 'all', label: t('filters.allTime') }
                  ]}
                />
              </Form.Group>

              {/* Analysis Type */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.analysisType')}</Form.Label>
                <CustomDropdown
                  value={filters.analysisType}
                  onChange={(value) => onFilterChange('analysisType', value)}
                  options={[
                    { value: 'none', label: t('filters.none') },
                    { value: 'rolling_avg_3h', label: t('filters.avg3h') },
                    { value: 'rolling_avg_6h', label: t('filters.avg6h') },
                    { value: 'rolling_avg_24h', label: t('filters.avg24h') },
                    { value: 'all', label: t('filters.allAnalyses') }
                  ]}
                />
              </Form.Group>

              {/* ── Calibration Correction (admins only: calibrationHook is null otherwise) ── */}
              {calibrationHook && (
              <Form.Group className="mb-2">
                <Form.Check
                  type="checkbox"
                  id="calibration-mode-check"
                  label="Calibration Correction"
                  checked={filters.calibrationMode || false}
                  onChange={(e) => onFilterChange('calibrationMode', e.target.checked)}
                  className="small"
                />
                <small className="text-muted d-block" style={{ fontSize: '0.7rem' }}>
                  Non-destructive, audited, reversible
                </small>
              </Form.Group>
              )}

              {filters.calibrationMode && calibrationHook && (
                <div style={{
                  backgroundColor: '#0c1c35',
                  padding: '8px',
                  borderRadius: '4px',
                  border: '1px solid #2a3f5f',
                  marginBottom: '8px',
                }}>
                  <Form.Label className="small mb-1" style={{ color: '#00ff99', fontWeight: 600 }}>
                    Correction Window
                  </Form.Label>

                  <Button
                    variant="outline-success"
                    size="sm"
                    className="w-100 mb-2"
                    style={{ fontSize: '0.75rem' }}
                    disabled={!selectedPoints || selectedPoints.length !== 2}
                    title={!selectedPoints || selectedPoints.length !== 2 ? 'Click two points on the graph first' : undefined}
                    onClick={() => {
                      // Sort by time to ensure start < end. Chart times are local wall-clock times:
                      // format their local parts (toISOString() would shift them to UTC, 2–3 h early).
                      const sorted = [...selectedPoints].sort((a, b) => new Date(a.x) - new Date(b.x));
                      const pad = (n) => String(n).padStart(2, '0');
                      const local = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
                      onFilterChange('calibrationStart', local(new Date(sorted[0].x)));
                      onFilterChange('calibrationEnd', local(new Date(sorted[1].x)));
                    }}
                  >
                    🎯 Use Graph Selection
                  </Button>
                  {(!selectedPoints || selectedPoints.length !== 2) && (
                    <small className="d-block mb-2" style={{ fontSize: '0.65rem', color: '#8FA3BD', marginTop: '-4px' }}>
                      Click two points on the graph to set the window.
                    </small>
                  )}

                  <Form.Group className="mb-1">
                    <Form.Label htmlFor="calibration-start" className="small mb-0" style={{ fontSize: '0.7rem' }}>
                      Start (exact time)
                    </Form.Label>
                    <Form.Control
                      id="calibration-start"
                      type="datetime-local"
                      size="sm"
                      value={filters.calibrationStart || ''}
                      onChange={(e) => onFilterChange('calibrationStart', e.target.value || null)}
                      style={{ fontSize: '0.75rem' }}
                    />
                  </Form.Group>

                  <Form.Group className="mb-1">
                    <Form.Label htmlFor="calibration-end" className="small mb-0" style={{ fontSize: '0.7rem' }}>
                      End (exact time)
                    </Form.Label>
                    <Form.Control
                      id="calibration-end"
                      type="datetime-local"
                      size="sm"
                      value={filters.calibrationEnd || ''}
                      onChange={(e) => onFilterChange('calibrationEnd', e.target.value || null)}
                      style={{ fontSize: '0.75rem' }}
                    />
                  </Form.Group>

                  <Form.Group className="mb-2">
                    <Form.Label htmlFor="calibration-type" className="small mb-0" style={{ fontSize: '0.7rem' }}>
                      Correction Type
                    </Form.Label>
                    <Form.Select
                      id="calibration-type"
                      value={filters.calibrationCorrectionType || 'offset'}
                      onChange={(e) => onFilterChange('calibrationCorrectionType', e.target.value)}
                      size="sm"
                      style={{ fontSize: '0.75rem' }}
                    >
                      <option value="offset">Vertical Offset (shift)</option>
                      <option value="interpolate">Interpolate (bridge / fill deleted)</option>
                      <option value="relative">Relative Gap Calibration</option>
                      <option value="delete">Delete points</option>
                      <option value="restore">Restore original (raw)</option>
                      <option value="manual">Typed values (table)</option>
                    </Form.Select>
                    {filters.calibrationCorrectionType === 'delete' && (
                      <small className="text-info d-block mt-1" style={{ fontSize: '0.65rem' }}>
                        Selected samples are left out of the validated series; the raw sample is kept.
                      </small>
                    )}
                    {filters.calibrationCorrectionType === 'manual' && (
                      <small className="text-info d-block mt-1" style={{ fontSize: '0.65rem' }}>
                        Type corrected values in the Table view, then Preview.
                      </small>
                    )}
                    {filters.calibrationCorrectionType === 'interpolate' && (
                      <small className="text-info d-block mt-1" style={{ fontSize: '0.65rem' }}>
                        ℹ️ Removes spikes by linear interpolation. Offset field disabled.
                      </small>
                    )}
                  </Form.Group>

                  <PointEditor cal={calibrationHook} onOpenTable={() => setShowTable(true)} />
                  <CalibrationTable
                    show={showTable}
                    onHide={() => setShowTable(false)}
                    station={calibrationHook.targetStation}
                    samples={calibrationHook.samples?.samples}
                    selection={calibrationHook.selection}
                    edits={calibrationHook.edits}
                    onToggle={calibrationHook.toggleSample}
                    onSetSelected={calibrationHook.setSelected}
                    onEdit={calibrationHook.setEdit}
                    onClearEdits={calibrationHook.clearEdits}
                    onPreviewEdits={() => { setShowTable(false); calibrationHook.previewAs('manual'); }}
                  />

                  {filters.calibrationCorrectionType === 'relative' && (
                    <div className="mb-2">
                      <OffsetInput
                        id="calibration-gap"
                        label="Expected gap: Target − Reference (metres)"
                        sliderLabel="Expected gap slider"
                        suggestionLabel="Typical gap"
                        value={filters.calibrationExpectedGap ?? 0}
                        onChange={(v) => onFilterChange('calibrationExpectedGap', v)}
                        onValidity={calibrationHook.setGapValid}
                        suggestion={calibrationHook.gapSuggestion
                          ? { value: calibrationHook.gapSuggestion.value,
                              confidence: `${calibrationHook.gapSuggestion.days} d before, ${calibrationHook.gapSuggestion.confidence}` }
                          : null}
                      />
                      <Button variant="outline-info" size="sm" className="w-100 mb-2" style={{ fontSize: '0.72rem' }}
                              onClick={() => calibrationHook.fetchGapSuggestion(7)}
                              disabled={calibrationHook.isLoadingGap || !filters.calibrationReference || filters.calibrationReference === 'none'}>
                        {calibrationHook.isLoadingGap ? 'Measuring…' : '📏 Measure typical gap (7 days before)'}
                      </Button>
                      <fieldset className="mb-1">
                        <legend className="small mb-1" style={{ fontSize: '0.7rem', float: 'none' }}>Correction strength</legend>
                        <Form.Check type="radio" id="strength-follow" name="calibration-strength" className="small"
                                    label="Follow reference (Target = Ref + Gap)"
                                    checked={(filters.calibrationStrength || 'follow') === 'follow'}
                                    onChange={() => onFilterChange('calibrationStrength', 'follow')} />
                        <Form.Check type="radio" id="strength-level" name="calibration-strength" className="small"
                                    label="Level shift (one constant, keeps own signal)"
                                    checked={filters.calibrationStrength === 'level'}
                                    onChange={() => onFilterChange('calibrationStrength', 'level')} />
                      </fieldset>
                    </div>
                  )}

                  {filters.calibrationCorrectionType === 'offset' && (
                    <OffsetInput
                      value={filters.calibrationOffset ?? 0}
                      onChange={(v) => onFilterChange('calibrationOffset', v)}
                      onValidity={calibrationHook.setOffsetValid}
                      suggestion={calibrationHook.suggestion}
                    />
                  )}

                  <Form.Group className="mb-2">
                    <Form.Label htmlFor="calibration-reference" className="small mb-0" style={{ fontSize: '0.7rem' }}>
                      {filters.calibrationCorrectionType === 'relative' ? 'Reference station' : 'Compare with station'}
                      {calibrationHook.isLoadingReferences && <span style={{ color: '#8FA3BD' }}> · checking coverage…</span>}
                    </Form.Label>
                    <Form.Select
                      id="calibration-reference"
                      size="sm"
                      value={filters.calibrationReference || 'none'}
                      onChange={(e) => onFilterChange('calibrationReference', e.target.value)}
                      style={{ fontSize: '0.75rem' }}
                    >
                      <option value="none">None</option>
                      {(calibrationHook.references
                        ? calibrationHook.references.map((r) => ({
                            value: r.station,
                            label: r.coverage > 0 ? `${r.station} · ${Math.round(r.coverage * 100)}%` : `${r.station} · no data in window`,
                            disabled: r.coverage === 0,
                          }))
                        : (stations || [])
                            .filter((st) => st !== calibrationHook.targetStation && st !== 'All Stations')
                            .map((st) => ({ value: st, label: st, disabled: false }))
                      ).map((o) => (
                        <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>
                      ))}
                    </Form.Select>
                    {calibrationHook.references && (
                      <small className="d-block mt-1" style={{ fontSize: '0.62rem', color: '#8FA3BD' }}>
                        % = share of the window with a reference sample within ±2 min
                      </small>
                    )}
                  </Form.Group>

                  {filters.calibrationCorrectionType === 'relative' && (
                    <Form.Group className="mb-2">
                      <Form.Label htmlFor="drift-threshold" className="small mb-0" style={{ fontSize: '0.7rem' }}>
                        Drift threshold (metres)
                      </Form.Label>
                      <Form.Select id="drift-threshold" size="sm" style={{ fontSize: '0.75rem' }}
                                   value={String(filters.calibrationDriftThreshold ?? 0.05)}
                                   onChange={(e) => onFilterChange('calibrationDriftThreshold', Number(e.target.value))}>
                        <option value="0.02">0.02 m (sensitive)</option>
                        <option value="0.03">0.03 m</option>
                        <option value="0.05">0.05 m (standard)</option>
                        <option value="0.1">0.10 m</option>
                        <option value="0.2">0.20 m (coarse)</option>
                      </Form.Select>
                    </Form.Group>
                  )}

                  <Button
                    variant="outline-info"
                    size="sm"
                    className="w-100 mb-1"
                    style={{ fontSize: '0.75rem' }}
                    onClick={calibrationHook.fetchSuggest}
                    disabled={calibrationHook.isLoadingSuggest}
                  >
                    {calibrationHook.isLoadingSuggest
                      ? 'Detecting…'
                      : filters.calibrationCorrectionType === 'relative' ? '🔎 Detect Drift (snap window)' : '⚡ Auto-Suggest Offset'}
                  </Button>

                  <Button
                    variant="outline-warning"
                    size="sm"
                    className="w-100"
                    style={{ fontSize: '0.75rem' }}
                    onClick={calibrationHook.fetchPreview}
                    disabled={calibrationHook.isLoadingPreview || calibrationHook.offsetBlocked}
                  >
                    {calibrationHook.isLoadingPreview ? 'Loading…' : '👁 Preview Correction'}
                  </Button>

                  {calibrationHook.error && (
                    <small role="alert" className="text-danger d-block mt-1" style={{ fontSize: '0.7rem' }}>
                      {calibrationHook.error}
                    </small>
                  )}

                  {/* Stays visible after "Correct this" switches to offset mode */}
                  <DriftPanel
                    drift={calibrationHook.drift}
                    threshold={filters.calibrationDriftThreshold ?? 0.05}
                    onApplyEpisode={calibrationHook.applyEpisode}
                  />
                </div>
              )}

              {/* Show Anomalies */}
              <Form.Group className="mb-2">
                <Form.Check
                  type="checkbox"
                  label={t('filters.showAnomalies')}
                  checked={filters.showAnomalies}
                  onChange={(e) => onFilterChange('showAnomalies', e.target.checked)}
                  className="small"
                />
                <small className="text-muted d-block" style={{ fontSize: '0.7rem' }}>
                  {t('filters.anomaliesHint')}
                </small>
              </Form.Group>

              <Form.Group className="mb-2">
                <Form.Check
                  type="checkbox"
                  id="sun-times-check"
                  label={t('filters.showSun')}
                  checked={filters.showSunTimes !== false}
                  onChange={(e) => onFilterChange('showSunTimes', e.target.checked)}
                  className="small"
                />
              </Form.Group>

              {/* Prediction Models */}
              <Form.Group className="mb-2">
                <Form.Label className="small mb-1">{t('filters.predictionModels')}</Form.Label>
                <div style={{
                  backgroundColor: '#0c1c35',
                  padding: '6px',
                  borderRadius: '4px',
                  border: '1px solid #2a3f5f'
                }}>
                  <Form.Check
                    type="checkbox"
                    id="kalman-check"
                    label={t('filters.kalman')}
                    checked={filters.predictionModels?.includes('kalman_filter') || false}
                    onChange={() => onModelChange('kalman_filter')}
                    className="small"
                  />
                  <Form.Check
                    type="checkbox"
                    id="ensemble-check"
                    label={t('filters.ensemble')}
                    checked={filters.predictionModels?.includes('ensemble') || false}
                    onChange={() => onModelChange('ensemble')}
                    className="small"
                  />
                  <Form.Check
                    type="checkbox"
                    id="arima-check"
                    label="ARIMA"
                    checked={filters.predictionModels?.includes('arima') || false}
                    onChange={() => onModelChange('arima')}
                    className="small"
                  />
                </div>
                {selectedStations.length > 3 && filters.predictionModels.length > 0 && (
                  <small className="text-warning" style={{ fontSize: '0.7rem' }}>
                    {t('filters.max3')}
                  </small>
                )}
              </Form.Group>

              {/* Forecast Period */}
              {filters.predictionModels.length > 0 && (
                <Form.Group className="mb-2">
                  <Form.Label className="small mb-1">{t('filters.forecastPeriod')}</Form.Label>
                  <Form.Select
                    size="sm"
                    value={forecastValue}
                    onChange={(e) => onFilterChange('forecastHours', parseInt(e.target.value, 10))}
                  >
                    {forecastOptions.map(([h, key]) => <option key={h} value={h}>{t(`filters.${key}`)}</option>)}
                  </Form.Select>
                  <small className="text-muted d-block mt-1">
                    {t('filters.currentHours', { n: forecastValue })}{maxHours <= 72 ? ` ${t('filters.upTo3Days')}` : ''}
                  </small>
                </Form.Group>
              )}

              {/* Export Buttons */}
              <Row className="mt-2">
                <Col>
                  <Button
                    variant="outline-primary"
                    size="sm"
                    className="w-100 py-1"
                    onClick={onExportGraph}
                    style={{ fontSize: '0.75rem' }}
                  >
                    {t('filters.exportGraph')}
                  </Button>
                </Col>
                <Col>
                  <Button
                    variant="outline-primary"
                    size="sm"
                    className="w-100 py-1"
                    onClick={onExportData}
                    disabled={exporting}
                    title={t('filters.fullResolution')}
                    style={{ fontSize: '0.75rem' }}
                  >
                    {exporting ? t('filters.preparing') : t('filters.exportExcel')}
                  </Button>
                </Col>
              </Row>
              {onExportCsv && (
                <Row className="mt-1">
                  <Col>
                    <Button variant="outline-secondary" size="sm" className="w-100 py-1"
                            onClick={onExportCsv} disabled={exporting} style={{ fontSize: '0.75rem' }}
                            title={t('filters.fullResolution')}>
                      {t('filters.downloadCsv')}
                    </Button>
                  </Col>
                  {onExportRawCsv && calibrationHook && (
                    <Col>
                      <Button variant="outline-secondary" size="sm" className="w-100 py-1"
                              onClick={onExportRawCsv} disabled={exporting} style={{ fontSize: '0.75rem' }}
                              title="Original logger values with each sample's offset and deleted flag (admins)">
                        {t('filters.rawCsv')}
                      </Button>
                    </Col>
                  )}
                </Row>
              )}
            </Card.Body>
          </Card>
  );

  if (!isMobile) return <div id="filters-collapse">{body}</div>;

  // Phones: a compact bar that opens the filters as a bottom sheet over the page
  return (
    <>
      <button type="button" className="filters-bar" onClick={() => setFiltersOpen(true)}
              aria-haspopup="dialog" aria-expanded={filtersOpen}>
        <span className="filters-bar-icon" aria-hidden="true">⚙</span>
        <span className="filters-bar-title">{t('filters.show')}</span>
        <span className="filters-bar-summary">{summary}</span>
        <span className="filters-bar-chevron" aria-hidden="true">▾</span>
      </button>
      <Offcanvas show={filtersOpen} onHide={() => setFiltersOpen(false)} placement="bottom"
                 className="filters-sheet" aria-labelledby="filters-sheet-title">
        <Offcanvas.Header closeButton closeVariant="white">
          <Offcanvas.Title id="filters-sheet-title">{t('filters.filters')}</Offcanvas.Title>
        </Offcanvas.Header>
        <Offcanvas.Body>{body}</Offcanvas.Body>
        <div className="filters-sheet-footer">
          <Button variant="primary" className="w-100" onClick={() => setFiltersOpen(false)}>{t('filters.done')}</Button>
        </div>
      </Offcanvas>
    </>
  );
};

export default React.memo(DashboardFilters);

import { API_BASE_URL } from '../config';
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Card, Row, Col, Badge, Spinner, Button } from 'react-bootstrap';
import { parseWaveHeight, parseWindInfo, getWaveRiskColor, getWindRiskColor, locationName, forecastTitle } from '../utils/imsCodeTranslations';
import { useI18n } from '../i18n';

const SeaForecastView = ({ apiBaseUrl }) => {
  const { t, lang, locale, stationName } = useI18n();
  const [forecastData, setForecastData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // ✅ FIX 2.3: Stable API URL to prevent unnecessary re-renders
  const stableApiUrl = useMemo(() => {
    return apiBaseUrl || API_BASE_URL;
  }, [apiBaseUrl]);

  const fetchForecastData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      console.log('Fetching forecast from:', `${stableApiUrl}/api/sea-forecast`);
      const response = await fetch(`${stableApiUrl}/api/sea-forecast`);
      if (response.ok) {
        const data = await response.json();
        console.log('Forecast data received:', data);
        setForecastData(data);
      } else {
        const errorMsg = `Failed to fetch forecast data: ${response.status}`;
        console.error(errorMsg);
        setError(errorMsg);
      }
    } catch (err) {
      console.error('Forecast fetch error:', err);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [stableApiUrl]); // ✅ Changed from [apiBaseUrl]

  useEffect(() => {
    fetchForecastData();
    const interval = setInterval(fetchForecastData, 30 * 60 * 1000);
    return () => clearInterval(interval);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fetchForecastData]);

  const formatDateTime = (dateTimeStr) => {
    return new Date(dateTimeStr).toLocaleString(locale, {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit'
    });
  };



  const getUvSeverityColor = (uvValue) => {
    if (uvValue === null || uvValue === undefined || uvValue === '') return 'secondary';
    if (uvValue >= 8) return 'danger';
    if (uvValue >= 6) return 'warning';
    if (uvValue >= 3) return 'info';
    return 'success';
  };

  const getCurrentHourUvIndex = (uvInfo) => {
    if (!uvInfo || !Array.isArray(uvInfo.hourly_values) || uvInfo.hourly_values.length === 0) {
      return null;
    }
    const now = new Date();
    for (const entry of uvInfo.hourly_values) {
      const from = new Date(entry.from);
      const to = new Date(entry.to);
      if (!isNaN(from) && !isNaN(to) && from <= now && now < to) {
        return entry.index;
      }
    }
    return null;
  };

  const formatUvDisplay = (uvInfo) => {
    if (!uvInfo || uvInfo.value === null || uvInfo.value === undefined || uvInfo.value === '') {
      return t('ims.na');
    }
    const base = (uvInfo.display || `${uvInfo.value}`)
      .replace(/\((Very High|High|Moderate|Low)\)/, (m, lvl) => `(${t(`ims.uvLevel.${lvl}`)})`);
    const current = getCurrentHourUvIndex(uvInfo);
    if (current === null || current === undefined) {
      return base;
    }
    // Append the current real-time hourly index inside the parentheses:
    // "0-11 (Very High)" -> "0-11 (Very High, 9)"
    return base.replace(/\)$/, `, ${current})`);
  };

  if (loading) {
    return (
      <div className="text-center p-5">
        <Spinner animation="border" variant="primary" />
        <p className="mt-2">{t('ims.loadingSea')}</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="text-center p-5">
        <p className="text-danger">{t('ims.error', { msg: error })}</p>
      </div>
    );
  }

  if (!forecastData || !forecastData.locations) {
    return (
      <div className="text-center p-5">
        <p>{t('ims.noData')}</p>
      </div>
    );
  }

  return (
    <div style={{ position: 'relative', paddingBottom: '30px' }}>
      {/* Header */}
      <Card className="mb-3">
        <Card.Body>
          <Row>
            <Col>
              <h5 className="mb-1">{forecastTitle(forecastData.metadata?.title, lang)}</h5>
              <small style={{ color: '#FFFFFF' }}>
                {lang === 'en' ? forecastData.metadata?.organization : t('ims.org')} | {t('ims.issued')}: {formatDateTime(forecastData.metadata?.issue_datetime)}
              </small>
              {forecastData.metadata?.stale && (
                <div className="mt-1" style={{ color: '#ffc107', fontSize: '0.8rem' }}>
                  ⚠️ {forecastData.metadata?.source === 'cache'
                    ? t('ims.staleCache')
                    : t('ims.staleOld')}
                </div>
              )}
            </Col>
            <Col xs="auto">
              <Button 
                variant="outline-primary" 
                size="sm" 
                onClick={fetchForecastData}
                disabled={loading}
              >
                {loading ? <Spinner size="sm" /> : '🔄'} {t('ims.refresh')}
              </Button>
            </Col>
          </Row>
        </Card.Body>
      </Card>

      {/* Forecast Cards */}
      <Row>
        {forecastData.locations.map((location) => (
          <Col key={location.id} xs={12} lg={6} xl={4} className="mb-3">
            <Card className="h-100">
              <Card.Header>
                <h6 className="mb-0">
                  {locationName(location, lang)}
                  <small className="text-muted d-block">
                    {lang === 'he' ? location.name_eng : location.name_heb}
                    {location.name_eng === 'Northern Coast' && <span className="text-info"> • {stationName('Acre')}, {stationName('Haifa')}</span>}
                    {location.name_eng === 'Central Coast' && <span className="text-info"> • {stationName('Yafo')}</span>}
                    {location.name_eng === 'Southern Coast' && <span className="text-info"> • {stationName('Ashdod')}, {stationName('Ashkelon')}</span>}
                    {location.name_eng === 'Sea of Galilee' && <span className="text-info"> • {t('ims.warn.zones.kinneret')}</span>}
                  </small>
                </h6>
              </Card.Header>
              <Card.Body>
                {location.forecasts.map((forecast, idx) => (
                  <div key={idx} className={`forecast-period ${idx > 0 ? 'mt-3 pt-3 border-top' : ''}`}>
                    <div className="mb-2 text-sm-start text-center">
                      <Badge bg="info" className="me-2">
                        {formatDateTime(forecast.from)} - {formatDateTime(forecast.to)}
                      </Badge>
                    </div>
                    
                    <Row className="g-2">
                      <Col xs={12}>
                        <div className="d-flex justify-content-between align-items-center">
                          <span className="small">{t('ims.waveHeight')}:</span>
                          <Badge bg={getWaveRiskColor(forecast.elements.wave_height)}>
                            {parseWaveHeight(forecast.elements.wave_height, lang)}
                          </Badge>
                        </div>
                      </Col>
                      
                      <Col xs={12}>
                        <div className="d-flex justify-content-between align-items-center">
                          <span className="small">{t('ims.seaTemp')}:</span>
                          <Badge bg="primary">
                            {forecast.elements.sea_temperature}°C
                          </Badge>
                        </div>
                      </Col>
                      
                      <Col xs={12}>
                        <div className="d-flex justify-content-between align-items-center">
                          <span className="small">{t('ims.wind')}:</span>
                          <Badge bg={getWindRiskColor(forecast.elements.wind)}>
                            {parseWindInfo(forecast.elements.wind, lang)}
                          </Badge>
                        </div>
                      </Col>

                      <Col xs={12}>
                        <div className="d-flex justify-content-between align-items-center">
                          <span className="small">{t('ims.uv')}:</span>
                          <Badge bg={getUvSeverityColor(forecast.elements.uv_index?.value)}>
                            {formatUvDisplay(forecast.elements.uv_index)}
                          </Badge>
                        </div>
                      </Col>
                    </Row>
                  </div>
                ))}
              </Card.Body>
            </Card>
          </Col>
        ))}
      </Row>
      
      {/* IMS Copyright */}
      <div className="text-center mt-3">
        <small className="text-muted">{t('ims.imsForecast')}</small>
      </div>
      
      <div style={{ 
        position: 'absolute', 
        bottom: '10px', 
        insetInlineEnd: '10px', 
        fontSize: '12px'
      }}>
        <a 
          href={`https://ims.gov.il/${lang === 'he' ? 'he' : lang === 'ar' ? 'ar' : 'en'}/coasts`} 
          target="_blank" 
          rel="noopener noreferrer"
          style={{
            color: '#666',
            textDecoration: 'none'
          }}
          onMouseEnter={(e) => e.target.style.textDecoration = 'underline'}
          onMouseLeave={(e) => e.target.style.textDecoration = 'none'}
        >
          {t('ims.imsForecast')} ©
        </a>
      </div>
    </div>
  );
};

export default SeaForecastView;
import { API_BASE_URL } from '../config';
import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { vh } from '../utils/uiScale';
import { Card, Row, Col, Button, Spinner, Tabs, Tab, Table } from 'react-bootstrap';
import { 
  parseWindInfo, 
  translateWeatherCode, 
  parseWaveHeight, 
  formatPressure, 
  formatVisibility,
  parseSwellInfo,
  locationName,
  forecastTitle
} from '../utils/imsCodeTranslations';
import { useI18n } from '../i18n';

const MarinersForecastView = ({ apiBaseUrl, isFullscreen = false }) => {
  const { t, lang, locale } = useI18n();
  const [forecastData, setForecastData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [activeTab, setActiveTab] = useState('table');
  const [iframeCreated, setIframeCreated] = useState(false);
  const [windowWidth, setWindowWidth] = useState(window.innerWidth);

  // Mobile detection
  useEffect(() => {
    const handleResize = () => setWindowWidth(window.innerWidth);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  const isMobile = windowWidth < 768;

  // Stabilize API URL to prevent duplicate calls
  const stableApiUrl = useMemo(() => {
    return apiBaseUrl || API_BASE_URL;
  }, [apiBaseUrl]);

  const fetchForecastData = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const response = await fetch(`${stableApiUrl}/api/mariners-forecast`);
      
      if (response.ok) {
        const data = await response.json();
        setForecastData(data);
      } else {
        setError(`Failed to fetch mariners forecast: ${response.status}`);
      }
    } catch (err) {
      console.error('Mariners forecast fetch error:', err);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [stableApiUrl]);

  useEffect(() => {
    fetchForecastData();
    const interval = setInterval(fetchForecastData, 30 * 60 * 1000);
    return () => clearInterval(interval);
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

  const exportTable = useCallback(() => {
    if (!forecastData?.locations) return;
    
    const csvData = [];
    csvData.push([
      t('ims.location'), t('ims.period'), t('ims.to'), t('ims.pressure'),
      t('ims.seaStatus'), t('ims.wind'), t('ims.visibility'), t('ims.weather'), t('ims.swell')
    ]);
    
    forecastData.locations.forEach(location => {
      location.forecasts.forEach(forecast => {
        csvData.push([
          `${locationName(location, lang)} (${lang === 'he' ? location.name_eng : location.name_heb})`,
          formatDateTime(forecast.from),
          formatDateTime(forecast.to),
          forecast.elements['Pressure'] ? 
            formatPressure(forecast.elements['Pressure'], lang) : t('ims.na'),
          forecast.elements['Sea status and waves height'] ? 
            parseWaveHeight(forecast.elements['Sea status and waves height'], lang) : t('ims.na'),
          forecast.elements['Wind direction and speed'] ? 
            parseWindInfo(forecast.elements['Wind direction and speed'], lang) : t('ims.na'),
          forecast.elements['Visibility'] ? 
            formatVisibility(forecast.elements['Visibility'], lang) : t('ims.na'),
          forecast.elements['Weather code'] ? 
            translateWeatherCode(forecast.elements['Weather code'], lang) : t('ims.na'),
          forecast.elements['Swell'] ? 
            parseSwellInfo(forecast.elements['Swell'], lang) : t('ims.na')
        ]);
      });
    });
    
    const csvContent = csvData.map(row => 
      row.map(cell => `"${cell}"`).join(',')
    ).join('\n');
    
    const blob = new Blob(['\ufeff' + csvContent], { type: 'text/csv;charset=utf-8' }); // BOM: Excel reads Hebrew/Arabic/Russian correctly
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `mariners_forecast_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forecastData, lang]);

  useEffect(() => {
    const handleExportEvent = () => exportTable();
    window.addEventListener('exportMarinersTable', handleExportEvent);
    return () => window.removeEventListener('exportMarinersTable', handleExportEvent);
  }, [exportTable]);

  if (loading) {
    return (
      <div className="text-center p-5">
        <Spinner animation="border" variant="primary" />
        <p className="mt-2">{t('ims.loadingMariners')}</p>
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
    <div style={{ width: '100%', height: isFullscreen ? '100%' : 'auto' }}>
      {/* Header - hidden in fullscreen */}
      {!isFullscreen && (
        <Card className="mb-3">
          <Card.Body>
            <Row>
              <Col>
                <h5 className="mb-1" style={{ fontSize: isMobile ? '1rem' : '1.25rem' }}>
                  {forecastTitle(forecastData.metadata?.title, lang)}
                </h5>
                <small style={{
                  color: '#FFFFFF',
                  fontSize: isMobile ? '0.75rem' : '0.875rem'
                }}>
                  {lang === 'en' ? forecastData.metadata?.organization : t('ims.org')} | {t('ims.issued')}: {formatDateTime(forecastData.metadata?.issue_datetime)}
                </small>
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
      )}

      {/* Tabs - hidden in fullscreen, show active content only */}
      {!isFullscreen && (
        <Tabs
          activeKey={activeTab}
          onSelect={(k) => setActiveTab(k)}
          className="mb-3"
        >
        <Tab eventKey="table" title={t('ims.tableView')}>
          {activeTab === 'table' && (
            <div style={{ 
              overflowX: 'auto',
              maxHeight: isFullscreen ? vh(100, '200px') : 'clamp(400px, 60vh, 600px)'
            }}>
              <Table 
                striped 
                bordered 
                hover 
                variant="dark" 
                size="sm"
                responsive
                style={{ minWidth: '1100px' }}
              >
                <thead style={{ backgroundColor: '#1e3c72' }}>
                  <tr>
                    <th style={{ minWidth: '150px' }}>📍 {t('ims.location')}</th>
                    <th style={{ minWidth: '160px' }}>⏰ {t('ims.period')}</th>
                    <th style={{ minWidth: '100px' }}>🌡️ {t('ims.pressure')}</th>
                    <th style={{ minWidth: '180px' }}>🌊 {t('ims.seaStatus')}</th>
                    <th style={{ minWidth: '150px' }}>💨 {t('ims.wind')}</th>
                    <th style={{ minWidth: '100px' }}>👁️ {t('ims.visibility')}</th>
                    <th style={{ minWidth: '130px' }}>☁️ {t('ims.weather')}</th>
                    <th style={{ minWidth: '100px' }}>🌀 {t('ims.swell')}</th>
                  </tr>
                </thead>
                <tbody>
                  {forecastData.locations.map((location) =>
                    location.forecasts.map((forecast, idx) => (
                      <tr key={`${location.id}-${idx}`}>
                        <td>
                          <strong>{locationName(location, lang)}</strong>
                          <br />
                          <small style={{ color: '#FFFFFF' }}>{lang === 'he' ? location.name_eng : location.name_heb}</small>
                        </td>
                        <td>
                          <small>
                            {formatDateTime(forecast.from)}
                            <br />
                            {t('ims.to')}
                            <br />
                            {formatDateTime(forecast.to)}
                          </small>
                        </td>
                        <td>
                          {forecast.elements['Pressure'] ? 
                            formatPressure(forecast.elements['Pressure'], lang) : 
                            t('ims.na')
                          }
                        </td>
                        <td>
                          {forecast.elements['Sea status and waves height'] ? 
                            parseWaveHeight(forecast.elements['Sea status and waves height'], lang) : 
                            t('ims.na')
                          }
                        </td>
                        <td>
                          {forecast.elements['Wind direction and speed'] ? 
                            parseWindInfo(forecast.elements['Wind direction and speed'], lang) : 
                            t('ims.na')
                          }
                        </td>
                        <td>
                          {forecast.elements['Visibility'] ? 
                            formatVisibility(forecast.elements['Visibility'], lang) : 
                            t('ims.na')
                          }
                        </td>
                        <td>
                          {forecast.elements['Weather code'] ? 
                            translateWeatherCode(forecast.elements['Weather code'], lang) : 
                            t('ims.na')
                          }
                        </td>
                        <td>
                          {forecast.elements['Swell'] ? 
                            parseSwellInfo(forecast.elements['Swell'], lang) : 
                            t('ims.na')
                          }
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </Table>
            </div>
          )}
        </Tab>
        
        <Tab eventKey="map" title={t('ims.mapView')}>
          <div 
            style={{ 
              width: '100%', 
              height: isFullscreen ? vh(100, '200px') : (isMobile ? '350px' : 'clamp(400px, 60vh, 600px)'), 
              border: '1px solid #2a4a8c', 
              borderRadius: '8px', 
              overflow: 'hidden' 
            }}
          >
            {!iframeCreated && activeTab === 'map' && (() => {
              setIframeCreated(true);
              return null;
            })()}
            {iframeCreated && (
              <iframe
                src={`${stableApiUrl}/api/mariners-mapframe`}
                style={{ width: '100%', height: '100%', border: 'none' }}
                title="Mariners Forecast Map"
                allow="geolocation; accelerometer; clipboard-write"
                sandbox="allow-scripts allow-same-origin allow-forms"
              />
            )}
          </div>
        </Tab>
      </Tabs>
      )}

      {/* Fullscreen: Show only active tab content without tabs */}
      {isFullscreen && activeTab === 'table' && (
        <div style={{
          width: '100%',
          height: '100%',
          overflowX: 'auto',
          overflowY: 'auto'
        }}>
          <Table
            striped
            bordered
            hover
            variant="dark"
            size="sm"
            style={{
              fontSize: isMobile ? '0.75rem' : '0.875rem',
              minWidth: '800px'
            }}
          >
            <thead>
              <tr>
                <th>{t('ims.validTime')}</th>
                <th>{t('ims.location')}</th>
                <th>{t('ims.wind')}</th>
                <th>{t('ims.waveHeight')}</th>
                <th>{t('ims.pressure')}</th>
                <th>{t('ims.visibility')}</th>
                <th>{t('ims.weather')}</th>
                <th>{t('ims.swell')}</th>
              </tr>
            </thead>
            <tbody>
              {forecastData.locations.map((location) =>
                location.forecasts.map((forecast, idx) => (
                  <tr key={`${location.id}-${idx}`}>
                    <td>
                      <small>
                        {formatDateTime(forecast.from)} - {formatDateTime(forecast.to)}
                      </small>
                    </td>
                    <td>
                      <strong>{locationName(location, lang)}</strong>
                      <br />
                      <small>{lang === 'he' ? location.name_eng : location.name_heb}</small>
                    </td>
                    <td>
                      {forecast.elements['Wind direction and speed'] ?
                        parseWindInfo(forecast.elements['Wind direction and speed'], lang) :
                        t('ims.na')
                      }
                    </td>
                    <td>
                      {forecast.elements['Sea status and waves height'] ?
                        parseWaveHeight(forecast.elements['Sea status and waves height'], lang) :
                        t('ims.na')
                      }
                    </td>
                    <td>
                      {forecast.elements['Pressure'] ?
                        formatPressure(forecast.elements['Pressure'], lang) :
                        t('ims.na')
                      }
                    </td>
                    <td>
                      {forecast.elements['Visibility'] ?
                        formatVisibility(forecast.elements['Visibility'], lang) :
                        t('ims.na')
                      }
                    </td>
                    <td>
                      {forecast.elements['Weather code'] ?
                        translateWeatherCode(forecast.elements['Weather code'], lang) :
                        t('ims.na')
                      }
                    </td>
                    <td>
                      {forecast.elements['Swell'] ?
                        parseSwellInfo(forecast.elements['Swell'], lang) :
                        t('ims.na')
                      }
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </Table>
        </div>
      )}

      {isFullscreen && activeTab === 'map' && (
        <div style={{
          width: '100%',
          height: '100%',
          overflow: 'hidden'
        }}>
          {!iframeCreated && (() => {
            setIframeCreated(true);
            return null;
          })()}
          {iframeCreated && (
            <iframe
              src={`${stableApiUrl}/api/mariners-mapframe`}
              style={{ width: '100%', height: '100%', border: 'none' }}
              title="Mariners Forecast Map"
              allow="geolocation; accelerometer; clipboard-write"
              sandbox="allow-scripts allow-same-origin allow-forms"
            />
          )}
        </div>
      )}

      {/* IMS Copyright - hidden in fullscreen */}
      {!isFullscreen && (
        <div className="text-center mt-3">
        <small className="text-muted">
          <a 
            href="https://ims.gov.il/he/marine" 
            target="_blank" 
            rel="noopener noreferrer"
            style={{ color: '#666', textDecoration: 'none' }}
          >
            {t('ims.imsMariners')} ©
          </a>
        </small>
        </div>
      )}
    </div>
  );
};

export default MarinersForecastView;
import React, { useState, useEffect } from 'react';
import { useI18n } from '../i18n';

const SEVERITY_COLOR = { red: '#dc3545', orange: '#fd7e14', yellow: '#ffc107' };
const ZONE_ICON = { sea: '🌊', aviation: '✈️', general: '⚠️' };
const IMS_PAGE = { he: 'he', ar: 'ar' };

// Severity from the structured field, else from the RSS text (fallback source)
const severityOf = (w) => {
  if (SEVERITY_COLOR[w.severity]) return w.severity;
  const m = /\b(red|orange|yellow)\b/i.exec(w.description || '');
  return m ? m[1].toLowerCase() : 'info';
};

const WarningsCard = ({ apiBaseUrl }) => {
  const { t, lang, locale } = useI18n();
  const [warnings, setWarnings] = useState([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [fetchFailed, setFetchFailed] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [isMobile, setIsMobile] = useState(window.innerWidth <= 768);
  const [touchStart, setTouchStart] = useState(null);
  const [touchEnd, setTouchEnd] = useState(null);

  useEffect(() => {
    const handleResize = () => setIsMobile(window.innerWidth <= 768);
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  useEffect(() => {
    const fetchWarnings = async () => {
      try {
        const response = await fetch(`${apiBaseUrl}/api/ims-warnings`);
        if (response.ok) {
          const data = await response.json();
          setWarnings(data.warnings || []);
          setCurrentIndex(0);
          setFetchFailed(false);
        } else {
          // Keep whatever we showed last; don't claim "No active alerts" when IMS is unreachable
          setFetchFailed(true);
        }
      } catch (error) {
        console.error('Error fetching warnings:', error);
        setFetchFailed(true);
      } finally {
        setLoading(false);
      }
    };

    fetchWarnings();
    const interval = setInterval(fetchWarnings, 10 * 60 * 1000);
    return () => clearInterval(interval);
  }, [apiBaseUrl]);

  // Only cycle through warnings on mobile when expanded
  useEffect(() => {
    if (warnings.length > 1 && isMobile && isExpanded) {
      const interval = setInterval(() => {
        setCurrentIndex(prev => (prev + 1) % warnings.length);
      }, 5000);
      return () => clearInterval(interval);
    }
  }, [warnings.length, isMobile, isExpanded]);

  const fmtTime = (iso) => {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return '';
    return d.toLocaleString(locale, {
      timeZone: 'Asia/Jerusalem', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
    });
  };

  // Headline in the UI language, built from the structured IMS fields
  const headline = (w) => {
    const sev = severityOf(w);
    const typeName = w.type_id ? t(`ims.warn.types.${w.type_id}`) : '';
    const type = typeName && !typeName.startsWith('ims.') ? typeName : (w.title_clean || w.type || '');
    const zones = (w.zones || []).map(z => t(`ims.warn.zones.${z}`)).join(', ');
    const when = w.upcoming && w.valid_from
      ? `${t('ims.warn.from', { time: fmtTime(w.valid_from) })} ${t('ims.warn.until', { time: fmtTime(w.valid_until) })}`
      : (w.valid_until ? t('ims.warn.until', { time: fmtTime(w.valid_until) }) : '');
    return { sev, type, zones, when, level: t(`ims.warn.${w.early ? 'early' : 'level'}.${sev}`) };
  };

  // Full IMS text: Hebrew for he, English otherwise (IMS publishes only these two)
  const imsText = (w) => {
    const text = lang === 'he' && w.text_he ? w.text_he : (w.text_en || w.description || '');
    return text.replace(/^update:\s*/i, '');
  };

  const handleTouchStart = (e) => { setTouchEnd(null); setTouchStart(e.targetTouches[0].clientX); };
  const handleTouchMove = (e) => setTouchEnd(e.targetTouches[0].clientX);
  const handleTouchEnd = () => {
    if (!touchStart || !touchEnd || !isExpanded || warnings.length <= 1) return;
    const distance = touchStart - touchEnd;
    if (distance > 50) setCurrentIndex(prev => (prev + 1) % warnings.length);
    else if (distance < -50) setCurrentIndex(prev => (prev - 1 + warnings.length) % warnings.length);
  };

  const badge = (bg, text, title, fg = 'white') => (
    <span title={title} style={{
      backgroundColor: bg, color: fg, padding: '1px 6px', borderRadius: '3px',
      fontSize: '0.7em', fontWeight: 'bold', marginInlineEnd: '6px', whiteSpace: 'nowrap',
    }}>{text}</span>
  );

  const renderWarning = (w, index, compact) => {
    const h = headline(w);
    const color = SEVERITY_COLOR[h.sev] || '#0d6efd';
    const cat = w.category || 'general';
    const detail = imsText(w);
    const showDetail = !compact && detail && (lang === 'he' || lang === 'en' || isExpanded);
    return (
      <div
        key={w.id || index}
        onClick={() => setIsExpanded(!isExpanded)}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        style={{
          cursor: 'pointer', padding: '2px 0',
          marginBottom: compact ? 0 : '8px',
          touchAction: isExpanded && warnings.length > 1 ? 'pan-x' : 'auto',
          opacity: w.upcoming ? 0.85 : 1,
        }}
      >
        <div style={{ whiteSpace: compact ? 'nowrap' : 'normal', overflow: 'hidden', textOverflow: 'ellipsis' }}>
          {badge(color, h.level, h.level, h.sev === 'yellow' ? '#212529' : 'white')}
          {cat !== 'general' && badge(cat === 'sea' ? '#0d6efd' : '#6c757d', `${ZONE_ICON[cat]} ${t(`ims.warn.cat.${cat}`)}`)}
          {w.upcoming && badge('#495057', t('ims.warn.upcoming'))}
          <strong>{h.type}</strong>
          {h.zones && <span> · {h.zones}</span>}
          {h.when && <span style={{ color: '#9ec5fe' }}> · {h.when}</span>}
        </div>
        {showDetail && (
          <div style={{ fontSize: '0.9em', color: '#cfd8e3', marginTop: '2px' }}
               dir={lang === 'he' ? 'rtl' : 'ltr'}
               title={lang !== 'he' && lang !== 'en' ? t('ims.warn.original') : undefined}>
            {lang !== 'he' && lang !== 'en' && <em>{t('ims.warn.original')}: </em>}
            {detail}
          </div>
        )}
      </div>
    );
  };

  if (loading) {
    return (
      <div className="stats-card h-100">
        <div className="card-body text-center p-3">
          <div className="spinner-border spinner-border-sm" role="status"></div>
        </div>
      </div>
    );
  }

  const warningCount = warnings.length;
  const seaCount = warnings.filter(w => w.category === 'sea').length;
  const top = warnings[isMobile && isExpanded ? currentIndex : 0];
  const color = top ? (SEVERITY_COLOR[severityOf(top)] || '#0d6efd') : '#28a745';
  const collapsed = isMobile && !isExpanded;

  return (
    <div
      className="stats-card"
      style={{
        borderInlineStart: `4px solid ${color}`,
        minHeight: collapsed ? '60px' : 'auto',
        maxHeight: collapsed ? '60px' : (isMobile ? 'none' : '220px'),
        overflowY: collapsed ? 'hidden' : 'auto',
        transition: 'all 0.3s ease',
      }}
    >
      <div className="card-body" style={{ padding: isMobile ? '8px 12px' : '12px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px', gap: '8px' }}>
          <h6 className="card-title mb-0" style={{ color, fontSize: isMobile ? '0.85rem' : '1rem' }}>
            ⚠️ {t('alerts.title')} ({warningCount}){seaCount > 0 && !isMobile ? ` · 🌊 ${t('ims.warn.seaCount', { n: seaCount })}` : ''}
          </h6>
          {isMobile && isExpanded && warningCount > 1 ? (
            <div style={{ fontSize: '0.7rem', color: '#4dabf5' }}>
              {currentIndex + 1}/{warningCount} • {t('alerts.swipe')} ↔️
            </div>
          ) : (
            <a href={`https://ims.gov.il/${IMS_PAGE[lang] || 'en'}/IMSWarnings`} target="_blank" rel="noopener noreferrer"
               onClick={(e) => e.stopPropagation()} style={{ fontSize: '0.7rem', color: '#9ec5fe', whiteSpace: 'nowrap' }}>
              {t('ims.warn.source')} ↗
            </a>
          )}
        </div>

        <div style={{ fontSize: isMobile ? '0.75rem' : '0.85rem', lineHeight: '1.4', color: 'white' }}>
          {warningCount === 0 && fetchFailed ? (
            <div className="text-warning">{t('alerts.unavailable')}</div>
          ) : warningCount === 0 ? (
            <div className="text-success">✓ {t('alerts.none')}</div>
          ) : collapsed ? (
            renderWarning(warnings[0], 0, true)
          ) : isMobile ? (
            renderWarning(warnings[currentIndex], currentIndex, false)
          ) : (
            warnings.map((w, i) => renderWarning(w, i, false))
          )}
        </div>
      </div>
    </div>
  );
};

export default React.memo(WarningsCard);

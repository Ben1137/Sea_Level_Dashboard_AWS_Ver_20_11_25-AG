import React, { useState, useEffect } from 'react';
import AccessibilityWidget from '../Accessibility/AccessibilityWidget';
import { UserMenu } from '../../auth/AuthProvider';
import { LanguageSelect, useI18n } from '../../i18n';

/**
 * One row on every screen: logo + title (+ clock) at the start, account / language / accessibility at the end.
 * On phones the title is the short one and the clock sits under it, so nothing wraps onto extra rows.
 */
const DashboardHeader = ({ isMobile }) => {
  const { t, locale } = useI18n();
  const [currentTime, setCurrentTime] = useState(new Date());

  useEffect(() => {
    const timer = setInterval(() => setCurrentTime(new Date()), isMobile ? 30000 : 1000);
    return () => clearInterval(timer);
  }, [isMobile]);

  const clock = currentTime.toLocaleString(locale, isMobile
    ? { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }
    : { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' });

  return (
    <header className="header app-header">
      <div className="header-brand">
        <img
          src="/assets/Mapi_Logo2.png"
          alt="Survey of Israel"
          onClick={() => window.location.reload()}
          className="header-logo"
        />
        <div className="header-titles">
          <h1 className="navbar-brand header-title">{isMobile ? t('app.titleShort') : t('app.title')}</h1>
          <div id="current-time">{clock}</div>
        </div>
      </div>
      <div className="header-actions">
        <UserMenu />
        <LanguageSelect />
        <AccessibilityWidget />
      </div>
    </header>
  );
};

export default React.memo(DashboardHeader);

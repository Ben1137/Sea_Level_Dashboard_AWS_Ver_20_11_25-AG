/**
 * Interface languages: English, Hebrew, Russian, Italian, Arabic.
 *
 *   const { t, lang, setLang, dir } = useI18n();
 *   t('kpi.currentLevel')                 → "Current Level" / "מפלס נוכחי" / …
 *   t('filters.stations', { n: 2 })       → "Stations (2/3)"
 *   stationName('Acre')                   → "עכו" in Hebrew (the value sent to the API stays "Acre")
 *
 * The choice is kept in localStorage ("sl.lang"); first visit follows the browser language.
 * Hebrew and Arabic switch the page to right-to-left (<html dir="rtl">). Missing keys fall back to English.
 * Data from outside (IMS alert texts, GovMap labels) arrives in its own language and is shown as is.
 */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import en from './en';
import he from './he';
import ru from './ru';
import it from './it';
import ar from './ar';
import { enGB, he as heLocale, ru as ruLocale, it as itLocale, ar as arLocale } from 'date-fns/locale';
import { IMS_DICTS } from './ims';

const DATE_LOCALES = { en: enGB, he: heLocale, ru: ruLocale, it: itLocale, ar: arLocale };

export const LANGUAGES = [
  { code: 'he', label: 'עברית', dir: 'rtl', locale: 'he-IL' },
  { code: 'en', label: 'English', dir: 'ltr', locale: 'en-GB' },
  { code: 'ar', label: 'العربية', dir: 'rtl', locale: 'ar' },
  { code: 'ru', label: 'Русский', dir: 'ltr', locale: 'ru-RU' },
  { code: 'it', label: 'Italiano', dir: 'ltr', locale: 'it-IT' },
];
const DICTS = Object.fromEntries(
  Object.entries({ en, he, ru, it, ar }).map(([l, d]) => [l, { ...d, ims: IMS_DICTS[l] }])
);
const STORAGE_KEY = 'sl.lang';

const lookup = (dict, key) => key.split('.').reduce((o, k) => (o && o[k] !== undefined ? o[k] : undefined), dict);

export function translate(lang, key, vars) {
  let s = lookup(DICTS[lang] || en, key);
  if (s === undefined) s = lookup(en, key);
  if (s === undefined) return key;
  if (vars) s = String(s).replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? vars[k] : m));
  return s;
}

function initialLang() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && DICTS[saved]) return saved;
  } catch (e) { /* storage unavailable */ }
  const nav = (navigator.language || 'en').slice(0, 2).toLowerCase();
  return DICTS[nav] ? nav : 'en';
}

const I18nContext = createContext({
  lang: 'en', dir: 'ltr', locale: 'en-GB', setLang: () => {}, t: (k, v) => translate('en', k, v), stationName: (s) => s,
});
export const useI18n = () => useContext(I18nContext);

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(initialLang);
  const meta = LANGUAGES.find((l) => l.code === lang) || LANGUAGES[1];

  useEffect(() => {
    const root = document.documentElement;
    root.lang = lang;
    root.dir = meta.dir;
    document.title = translate(lang, 'app.title');
  }, [lang, meta.dir]);

  const setLang = useCallback((code) => {
    if (!DICTS[code]) return;
    try { localStorage.setItem(STORAGE_KEY, code); } catch (e) { /* ignore */ }
    setLangState(code);
  }, []);

  const value = useMemo(() => {
    const t = (key, vars) => translate(lang, key, vars);
    return {
      lang, dir: meta.dir, locale: meta.locale, dateLocale: DATE_LOCALES[lang] || enGB, setLang, t,
      stationName: (s) => (s === 'All Stations' ? t('filters.allStations') : translate(lang, `station.${s}`) === `station.${s}` ? s : t(`station.${s}`)),
    };
  }, [lang, meta.dir, meta.locale, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/** Compact language picker (header). */
export function LanguageSelect({ className = '', style }) {
  const { lang, setLang, t } = useI18n();
  return (
    <select
      className={`lang-select ${className}`}
      style={style}
      value={lang}
      onChange={(e) => setLang(e.target.value)}
      aria-label={t('header.language')}
      title={t('header.language')}
    >
      {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
    </select>
  );
}

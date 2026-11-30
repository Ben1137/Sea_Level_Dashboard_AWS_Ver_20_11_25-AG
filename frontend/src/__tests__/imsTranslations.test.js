import React from 'react';
import { render, screen, act } from '@testing-library/react';
import { I18nProvider, translate } from '../i18n';
import { IMS_DICTS } from '../i18n/ims';
import {
  parseWaveHeight, parseWindInfo, translateWeatherCode, parseSwellInfo, locationName, forecastTitle,
} from '../utils/imsCodeTranslations';
import WarningsCard from '../components/WarningsCard';

const LANGS = ['en', 'he', 'ru', 'it', 'ar'];

test('IMS dictionaries have the same keys in every language', () => {
  const keys = (o, p = '') => Object.entries(o).flatMap(([k, v]) =>
    (v && typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
  const en = keys({ ...IMS_DICTS.en, locations: {} }).sort();
  LANGS.forEach((l) => expect(keys({ ...IMS_DICTS[l], locations: {} }).sort()).toEqual(en));
});

test('forecast codes are translated', () => {
  expect(parseWaveHeight('40   / 40-80')).toBe('Smooth to slight (40-80 cm)');
  expect(parseWaveHeight('40   / 40-80', 'ru')).toBe('Слабое – Лёгкое (40-80 см)');
  expect(parseWaveHeight('171   / 100-280', 'he')).toMatch(/^נוח עד בינוני/);
  expect(parseWindInfo('270-315/15-30', 'it')).toBe('Ponente (W)-Maestrale (NW) (15-30 km/h)');
  expect(translateWeatherCode('1540', 'ar')).toBe('غائم مع احتمال مطر');
  expect(parseSwellInfo('270', 'ru')).toBe('Западный');
  expect(parseSwellInfo('40', 'en')).toBe('Smooth to slight'); // sea-state code, not a wind sector
  expect(locationName({ name_eng: 'Gulf of Eilat', name_heb: 'מפרץ אילת' }, 'ru')).toBe('Эйлатский залив');
  expect(locationName({ name_eng: 'Delta', name_heb: 'דלתא' }, 'he')).toBe('דלתא');
  expect(forecastTitle('Mediterranian Sea Forecast (Morning)', 'it')).toBe('Previsioni per il Mediterraneo (mattina)');
  expect(translate('ru', 'ims.warn.types.13')).toBe('Турбулентность');
});

const WARNINGS = {
  warnings: [{
    id: '146111', type_id: '13', type: 'Turbulence', severity: 'yellow', early: false, category: 'aviation',
    zones: ['sea_north', 'sea_center'], valid_from: '2026-11-30T10:00:00+02:00', valid_until: '2026-11-30T14:00:00+02:00',
    upcoming: false, text_en: 'Yellow Warning of TURBULENCE in Sea - North', text_he: 'אזהרה צהובה על חיתחות בים צפון',
    title_clean: 'Turbulence', description: 'Yellow Warning of TURBULENCE in Sea - North',
  }],
};

async function renderIn(lang) {
  localStorage.setItem('sl.lang', lang);
  global.fetch = jest.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve(WARNINGS) }));
  await act(async () => {
    render(<I18nProvider><WarningsCard apiBaseUrl="" /></I18nProvider>);
  });
}

test('warnings card renders the warning in Russian', async () => {
  await renderIn('ru');
  expect(await screen.findByText('Турбулентность')).toBeInTheDocument();
  expect(screen.getByText(/Море \(север\), Море \(центр\)/)).toBeInTheDocument();
  expect(screen.getByText('Жёлтое предупреждение')).toBeInTheDocument();
});

test('warnings card shows the IMS Hebrew text in Hebrew', async () => {
  await renderIn('he');
  expect(await screen.findByText('חיתחות')).toBeInTheDocument();
  expect(screen.getByText('אזהרה צהובה על חיתחות בים צפון')).toBeInTheDocument();
});

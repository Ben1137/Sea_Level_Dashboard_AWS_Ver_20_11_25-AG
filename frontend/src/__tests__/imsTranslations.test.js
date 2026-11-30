import React from 'react';
import { render, screen, act } from '@testing-library/react';
import { I18nProvider, translate } from '../i18n';
import { IMS_DICTS } from '../i18n/ims';
import {
  parseWaveHeight, parseWindInfo, translateWeatherCode, parseSwellInfo, locationName, forecastTitle,
} from '../utils/imsCodeTranslations';
import WarningsCard from '../components/WarningsCard';
import { describeWarning } from '../utils/imsWarnings';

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

const ALL = ['sea_north', 'sea_center', 'sea_south', 'eilat', 'kinneret', 'north', 'center', 'south'];
const TURB = {
  id: '1', type_id: '13', severity: 'yellow', early: false, category: 'aviation', zones: ALL, upcoming: false,
  valid_from: '2026-11-30T14:00:00+02:00', valid_until: '2026-11-30T18:00:00+02:00',
};

test('Hebrew warning reads naturally (Ben\'s example)', () => {
  const h = describeWarning(TURB, 'he');
  expect(h.level).toBe('אזהרה צהובה');
  expect(h.categoryLabel).toBe('תעופה');
  expect(h.type).toBe('מערבולות אוויר');
  expect(h.typeEn).toBe('Turbulence');
  expect(h.zones).toBe('אזורי הים (צפון, מרכז, דרום), מפרץ אילת והערבה, הכנרת, צפון, מרכז, דרום');
  expect(h.validity).toBe('בתוקף עד 30/11, 18:00');
  expect(h.sentence).toBe('אזהרה צהובה מפני מערבולות אוויר בכל רחבי הארץ, ב-30/11 בין השעות 14:00 ל-18:00 (שעון מקומי).');
  expect(describeWarning({ ...TURB, type_id: '15' }, 'he').type).toBe('הצטברות קרח על כלי טיס');
});

test('partial areas and multi-day windows', () => {
  const w = { ...TURB, type_id: '3', category: 'sea', zones: ['sea_north', 'kinneret', 'north'],
    valid_from: '2026-12-01T20:00:00+02:00', valid_until: '2026-12-02T06:00:00+02:00' };
  expect(describeWarning(w, 'he').sentence)
    .toBe('אזהרה צהובה מפני ים גבוה ומסוכן לרחצה באזורי הים (צפון), בכנרת ובצפון, מ-01/12 בשעה 20:00 עד 02/12 בשעה 06:00 (שעון מקומי).');
  expect(describeWarning(w, 'en').sentence)
    .toBe('Yellow warning for high sea - swimming danger in Sea areas (north), Sea of Galilee and North, from 01/12 20:00 to 02/12 06:00 (local time).');
  expect(describeWarning(TURB, 'ru').sentence)
    .toBe('Жёлтое предупреждение: турбулентность по всей стране, 30/11 с 14:00 до 18:00 (местное время).');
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
  expect(screen.getAllByText(/Морские районы \(север, центр\)/).length).toBeGreaterThan(0);
  expect(screen.getByText('Жёлтое предупреждение')).toBeInTheDocument();
});

test('warnings card shows the Hebrew sentence', async () => {
  await renderIn('he');
  expect(await screen.findByText('מערבולות אוויר')).toBeInTheDocument();
  expect(screen.getByText(/אזהרה צהובה מפני מערבולות אוויר באזורי הים \(צפון, מרכז\), ב-30\/11 בין השעות 10:00 ל-14:00 \(שעון מקומי\)\./)).toBeInTheDocument();
});

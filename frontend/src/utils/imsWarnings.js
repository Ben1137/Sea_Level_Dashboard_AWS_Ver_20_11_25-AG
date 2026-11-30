// Builds the IMS warning headline + sentence in the UI language from the structured fields
// returned by /api/ims-warnings (type_id, severity, early, category, zones, valid_from/until).
import { IMS_DICTS } from '../i18n/ims';

const SEA = ['sea_north', 'sea_center', 'sea_south'];
const LAND_ORDER = ['eilat', 'kinneret', 'north', 'center', 'south'];
const ALL_ZONES = [...SEA, ...LAND_ORDER];

const fill = (tpl, vars) => String(tpl).replace(/\{(\w+)\}/g, (m, k) => (vars[k] !== undefined ? vars[k] : m));
const dict = (lang) => (IMS_DICTS[lang] || IMS_DICTS.en).warn;

// Israel-time parts → '30/11' and '18:00' (same digits in every language)
export function israelParts(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (isNaN(d)) return null;
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Jerusalem', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(d).map((x) => [x.type, x.value]));
  return { date: `${p.day}/${p.month}`, time: `${p.hour}:${p.minute}` };
}
const stamp = (iso) => { const p = israelParts(iso); return p ? `${p.date}, ${p.time}` : ''; };

// Zone names grouped: 'Sea areas (north, center, south), Gulf of Eilat & Arava, …'
export function zoneItems(zones, lang) {
  const z = dict(lang).zones;
  const set = new Set(zones || []);
  const items = [];
  const sea = SEA.filter((k) => set.has(k)).map((k) => z[k]);
  if (sea.length) items.push(fill(z.seaGroup, { list: sea.join(', ') }));
  LAND_ORDER.forEach((k) => set.has(k) && items.push(z[k]));
  return items;
}

const isWholeCountry = (zones) => ALL_ZONES.every((k) => (zones || []).includes(k));

function joinList(items, lang) {
  if (items.length < 2) return items.join('');
  const and = dict(lang).and;
  const last = items[items.length - 1];
  if (lang === 'he') return `${items.slice(0, -1).join(', ')} ${and}${last}`;
  return `${items.slice(0, -1).join(', ')} ${and} ${last}`;
}

// Hebrew locative: 'הכנרת' → 'בכנרת', 'צפון' → 'בצפון', 'אזורי הים (…)' → 'באזורי הים (…)'
const heIn = (s) => (s.startsWith('ה') ? `ב${s.slice(1)}` : `ב${s}`);

function whereText(zones, lang) {
  const w = dict(lang);
  if (isWholeCountry(zones)) return w.wholeCountry;
  let items = zoneItems(zones, lang);
  if (!items.length) return '';
  if (lang === 'he') items = items.map(heIn);
  return fill(w.inZones, { list: joinList(items, lang) });
}

function whenText(from, until, lang) {
  const w = dict(lang);
  const a = israelParts(from);
  const b = israelParts(until);
  if (a && b && a.date === b.date) return fill(w.sameDay, { date: a.date, from: a.time, to: b.time });
  if (a && b) return fill(w.multiDay, { d1: a.date, t1: a.time, d2: b.date, t2: b.time });
  if (b) return fill(w.untilOnly, { d2: b.date, t2: b.time });
  return '';
}

function typeName(w, lang) {
  const local = w.type_id && dict(lang).types[w.type_id];
  return local || w.type || w.title_clean || '';
}

/** Everything the card needs to show one warning in `lang`. */
export function describeWarning(w, lang) {
  const d = dict(lang);
  const sev = ['red', 'orange', 'yellow'].includes(w.severity) ? w.severity
    : ((/\b(red|orange|yellow)\b/i.exec(w.description || '') || [])[1] || 'info').toLowerCase();
  const level = d[w.early ? 'early' : 'level'][sev];
  const type = typeName(w, lang);
  const typeEn = lang !== 'en' && w.type_id ? IMS_DICTS.en.warn.types[w.type_id] : '';
  const zones = zoneItems(w.zones, lang).join(', ');
  const validity = w.upcoming && w.valid_from
    ? fill(d.validFromTo, { from: stamp(w.valid_from), to: stamp(w.valid_until) })
    : (w.valid_until ? fill(d.validUntil, { time: stamp(w.valid_until) }) : '');

  const where = whereText(w.zones, lang);
  const when = whenText(w.valid_from, w.valid_until, lang);
  const lowerType = ['en', 'ru', 'it'].includes(lang) ? type.toLowerCase() : type;
  const sentence = w.type_id && (where || when)
    ? fill(d.sentence, { level, type: lowerType, where, when }).replace(/\s+,/g, ',').replace(/\s{2,}/g, ' ').replace(/,\s*\./, '.')
    : (w.text_en || w.description || '');

  return {
    sev, level, type, typeEn, zones, validity, sentence,
    category: w.category || 'general',
    categoryLabel: d.cat[w.category || 'general'],
    original: (lang === 'he' && w.text_he ? w.text_he : w.text_en || w.description || '').replace(/^update:\s*/i, ''),
  };
}

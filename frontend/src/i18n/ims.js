// Translations for IMS content: warnings (types, colours, zones) and the sea / mariners
// forecasts (sea-state, weather and wind codes, locations, labels).
// IMS publishes only Hebrew and English, so the dashboard renders the structured codes itself.
// English strings for the forecast codes live in utils/imsCodeTranslations.js (the source).

// ---- sea state: IMS codes -> Douglas-scale terms
const SEA_TERMS = {
  he: { calm: 'שקט', rippled: 'אדוות', smooth: 'חלק', slight: 'נוח', moderate: 'בינוני', rough: 'גבה גלים', veryRough: 'גבה גלים מאוד', high: 'סוער', veryHigh: 'סוער מאוד', phenomenal: 'סוער ביותר' },
  ru: { calm: 'Штиль', rippled: 'Рябь', smooth: 'Слабое', slight: 'Лёгкое', moderate: 'Умеренное', rough: 'Неспокойное', veryRough: 'Крупное', high: 'Сильное', veryHigh: 'Очень сильное', phenomenal: 'Исключительное' },
  it: { calm: 'Calmo', rippled: 'Quasi calmo', smooth: 'Poco mosso', slight: 'Mosso', moderate: 'Molto mosso', rough: 'Agitato', veryRough: 'Molto agitato', high: 'Grosso', veryHigh: 'Molto grosso', phenomenal: 'Tempestoso' },
  ar: { calm: 'هادئ جدًا', rippled: 'متموج قليلًا', smooth: 'هادئ', slight: 'خفيف الموج', moderate: 'معتدل الموج', rough: 'مضطرب', veryRough: 'شديد الاضطراب', high: 'عالي الموج', veryHigh: 'عالي الموج جدًا', phenomenal: 'هائج' },
};
const RANGE = { he: '{a} עד {b}', ru: '{a} – {b}', it: 'da {a} a {b}', ar: 'من {a} إلى {b}' };
export const SEA_CODE_TERMS = {
  10: 'calm', 20: 'rippled', 30: 'smooth', 40: ['smooth', 'slight'], 50: 'slight', 55: ['slight', 'moderate'],
  60: 'moderate', 70: ['moderate', 'rough'], 80: 'rough', 90: ['rough', 'veryRough'], 110: 'veryRough',
  120: ['veryRough', 'high'], 130: 'high', 140: ['high', 'veryHigh'], 150: 'veryHigh', 160: 'phenomenal',
};
// IMS compound forecasts (161-171)
const SEA_SPECIAL = {
  he: {
    161: 'חלק, יהפוך לנוח.', 162: 'חלק, יהפוך לנוח בשעות היום.', 163: 'חלק, מחר יהפוך לנוח עד בינוני.',
    164: 'חלק, יהפוך לנוח עד בינוני.', 165: 'חלק עד נוח, יהפוך לבינוני.', 166: 'חלק בחוף המערבי, נוח בחוף המזרחי.',
    167: 'חלק עד נוח, יהפוך לנוח עד בינוני.', 168: 'נוח, יהפוך לבינוני.', 169: 'חלק עד נוח, יהפוך לבינוני עד גבה גלים.',
    170: 'נוח בגדה המערבית, בינוני בגדה המזרחית.', 171: 'נוח עד בינוני, יהפוך לבינוני עד גבה גלים.',
  },
  ru: {
    161: 'Слабое, переходящее в лёгкое.', 162: 'Слабое, днём лёгкое.', 163: 'Слабое, завтра лёгкое – умеренное.',
    164: 'Слабое, переходящее в лёгкое – умеренное.', 165: 'Слабое – лёгкое, переходящее в умеренное.',
    166: 'Слабое у западного берега, лёгкое у восточного.', 167: 'Слабое – лёгкое, переходящее в лёгкое – умеренное.',
    168: 'Лёгкое, переходящее в умеренное.', 169: 'Слабое – лёгкое, переходящее в умеренное – неспокойное.',
    170: 'Лёгкое у западного берега, умеренное у восточного.', 171: 'Лёгкое – умеренное, переходящее в умеренное – неспокойное.',
  },
  it: {
    161: 'Poco mosso, in aumento a mosso.', 162: 'Poco mosso, mosso durante il giorno.', 163: 'Poco mosso, domani da mosso a molto mosso.',
    164: 'Poco mosso, in aumento da mosso a molto mosso.', 165: 'Da poco mosso a mosso, in aumento a molto mosso.',
    166: 'Poco mosso sulla costa ovest, mosso sulla costa est.', 167: 'Da poco mosso a mosso, in aumento da mosso a molto mosso.',
    168: 'Mosso, in aumento a molto mosso.', 169: 'Da poco mosso a mosso, in aumento da molto mosso ad agitato.',
    170: 'Mosso sulla sponda ovest, molto mosso sulla sponda est.', 171: 'Da mosso a molto mosso, in aumento da molto mosso ad agitato.',
  },
  ar: {
    161: 'هادئ، يصبح خفيف الموج.', 162: 'هادئ، يصبح خفيف الموج خلال النهار.', 163: 'هادئ، يصبح غدًا خفيفًا إلى معتدل الموج.',
    164: 'هادئ، يصبح خفيفًا إلى معتدل الموج.', 165: 'هادئ إلى خفيف الموج، يصبح معتدلًا.', 166: 'هادئ على الساحل الغربي، خفيف الموج على الساحل الشرقي.',
    167: 'هادئ إلى خفيف الموج، يصبح خفيفًا إلى معتدل.', 168: 'خفيف الموج، يصبح معتدلًا.', 169: 'هادئ إلى خفيف الموج، يصبح معتدلًا إلى مضطرب.',
    170: 'خفيف الموج على الضفة الغربية، معتدل على الضفة الشرقية.', 171: 'خفيف إلى معتدل الموج، يصبح معتدلًا إلى مضطرب.',
  },
};

export function seaStateText(code, lang) {
  if (SEA_SPECIAL[lang] && SEA_SPECIAL[lang][code]) return SEA_SPECIAL[lang][code];
  const terms = SEA_TERMS[lang];
  const k = SEA_CODE_TERMS[code];
  if (!terms || !k) return null;
  if (Array.isArray(k)) return RANGE[lang].replace('{a}', terms[k[0]]).replace('{b}', terms[k[1]]);
  return terms[k];
}

// ---- weather codes
export const WEATHER = {
  he: {
    1010: 'סופות חול', 1020: 'סופות רעמים', 1030: 'ברד', 1040: 'סופת שלג', 1050: 'ממטרי שלג', 1060: 'שלג', 1070: 'שלג קל',
    1080: 'שלג מעורב בגשם', 1090: 'ממטרים', 1100: 'ממטרים פזורים', 1110: 'ממטרים מקומיים', 1120: 'ממטרים קלים',
    1130: 'גשם קופא', 1140: 'גשום', 1150: 'טפטוף, גשם קל', 1160: 'ערפל', 1170: 'אובך לח', 1180: 'עשן', 1190: 'אובך',
    1200: 'מעונן לגמרי', 1210: 'התבהרות', 1220: 'מעונן חלקית', 1230: 'מעונן', 1240: 'נאה', 1250: 'בהיר', 1260: 'רוחות ערות',
    1270: 'הביל', 1280: 'יבש', 1290: 'קפוא', 1300: 'קרה', 1310: 'חם', 1320: 'קר', 1330: 'התחממות', 1340: 'התקררות',
    1510: 'סוער', 1520: 'שלג כבד', 1530: 'מעונן חלקית, אפשרות לגשם', 1540: 'מעונן, אפשרות לגשם', 1560: 'מעונן, גשם קל',
    1570: 'אובך (אבק)', 1580: 'חם מאוד', 1590: 'קר מאוד',
  },
  ru: {
    1010: 'Песчаные бури', 1020: 'Грозы', 1030: 'Град', 1040: 'Метель', 1050: 'Снежные заряды', 1060: 'Снег', 1070: 'Небольшой снег',
    1080: 'Мокрый снег', 1090: 'Ливни', 1100: 'Местами ливни', 1110: 'Отдельные ливни', 1120: 'Небольшие ливни',
    1130: 'Ледяной дождь', 1140: 'Дождь', 1150: 'Морось, небольшой дождь', 1160: 'Туман', 1170: 'Дымка', 1180: 'Дым', 1190: 'Мгла',
    1200: 'Пасмурно', 1210: 'Прояснения', 1220: 'Переменная облачность', 1230: 'Облачно', 1240: 'Ясно, солнечно', 1250: 'Ясно',
    1260: 'Ветрено', 1270: 'Душно', 1280: 'Сухо', 1290: 'Мороз', 1300: 'Заморозки', 1310: 'Жарко', 1320: 'Холодно',
    1330: 'Потепление', 1340: 'Похолодание', 1510: 'Шторм', 1520: 'Сильный снег', 1530: 'Переменная облачность, возможен дождь',
    1540: 'Облачно, возможен дождь', 1560: 'Облачно, небольшой дождь', 1570: 'Пыль', 1580: 'Очень жарко', 1590: 'Очень холодно',
  },
  it: {
    1010: 'Tempeste di sabbia', 1020: 'Temporali', 1030: 'Grandine', 1040: 'Bufera di neve', 1050: 'Rovesci di neve', 1060: 'Neve',
    1070: 'Neve debole', 1080: 'Nevischio', 1090: 'Rovesci', 1100: 'Rovesci sparsi', 1110: 'Rovesci isolati', 1120: 'Rovesci deboli',
    1130: 'Pioggia gelata', 1140: 'Piovoso', 1150: 'Pioviggine, pioggia debole', 1160: 'Nebbia', 1170: 'Foschia', 1180: 'Fumo',
    1190: 'Caligine', 1200: 'Coperto', 1210: 'Schiarite', 1220: 'Parzialmente nuvoloso', 1230: 'Nuvoloso', 1240: 'Sereno, soleggiato',
    1250: 'Sereno', 1260: 'Ventoso', 1270: 'Afoso', 1280: 'Secco', 1290: 'Gelo', 1300: 'Brina', 1310: 'Caldo', 1320: 'Freddo',
    1330: 'In riscaldamento', 1340: 'In raffreddamento', 1510: 'Burrascoso', 1520: 'Neve forte',
    1530: 'Parzialmente nuvoloso, possibile pioggia', 1540: 'Nuvoloso, possibile pioggia', 1560: 'Nuvoloso, pioggia debole',
    1570: 'Polvere', 1580: 'Molto caldo', 1590: 'Molto freddo',
  },
  ar: {
    1010: 'عواصف رملية', 1020: 'عواصف رعدية', 1030: 'برد', 1040: 'عاصفة ثلجية', 1050: 'زخات ثلج', 1060: 'ثلج', 1070: 'ثلج خفيف',
    1080: 'مطر مختلط بالثلج', 1090: 'زخات', 1100: 'زخات متفرقة', 1110: 'زخات محلية', 1120: 'زخات خفيفة', 1130: 'مطر متجمد',
    1140: 'ماطر', 1150: 'رذاذ، مطر خفيف', 1160: 'ضباب', 1170: 'شبورة', 1180: 'دخان', 1190: 'غبار عالق', 1200: 'غائم كليًا',
    1210: 'انقشاع', 1220: 'غائم جزئيًا', 1230: 'غائم', 1240: 'مشمس', 1250: 'صافٍ', 1260: 'عاصف', 1270: 'رطب وحار', 1280: 'جاف',
    1290: 'متجمد', 1300: 'صقيع', 1310: 'حار', 1320: 'بارد', 1330: 'ارتفاع الحرارة', 1340: 'انخفاض الحرارة', 1510: 'عاصف جدًا',
    1520: 'ثلج كثيف', 1530: 'غائم جزئيًا مع احتمال مطر', 1540: 'غائم مع احتمال مطر', 1560: 'غائم، مطر خفيف', 1570: 'غبار',
    1580: 'حار جدًا', 1590: 'بارد جدًا',
  },
};

// ---- wind directions (IMS sector codes)
export const WIND_DIRS = {
  he: { '000': 'צפונית', '045': 'צפון-מזרחית', '090': 'מזרחית', '135': 'דרום-מזרחית', '180': 'דרומית', '225': 'דרום-מערבית', '270': 'מערבית', '315': 'צפון-מערבית', '360': 'צפונית' },
  ru: { '000': 'Северный', '045': 'Северо-восточный', '090': 'Восточный', '135': 'Юго-восточный', '180': 'Южный', '225': 'Юго-западный', '270': 'Западный', '315': 'Северо-западный', '360': 'Северный' },
  it: { '000': 'Tramontana (N)', '045': 'Grecale (NE)', '090': 'Levante (E)', '135': 'Scirocco (SE)', '180': 'Ostro (S)', '225': 'Libeccio (SW)', '270': 'Ponente (W)', '315': 'Maestrale (NW)', '360': 'Tramontana (N)' },
  ar: { '000': 'شمالية', '045': 'شمالية شرقية', '090': 'شرقية', '135': 'جنوبية شرقية', '180': 'جنوبية', '225': 'جنوبية غربية', '270': 'غربية', '315': 'شمالية غربية', '360': 'شمالية' },
};

export const UNITS = {
  en: { kmh: 'km/h', cm: 'cm', hpa: 'hPa', nm: 'nm' },
  he: { kmh: 'קמ"ש', cm: 'ס"מ', hpa: 'hPa', nm: 'מ"י' },
  ru: { kmh: 'км/ч', cm: 'см', hpa: 'гПа', nm: 'мор. миль' },
  it: { kmh: 'km/h', cm: 'cm', hpa: 'hPa', nm: 'mn' },
  ar: { kmh: 'كم/س', cm: 'سم', hpa: 'هيكتوباسكال', nm: 'ميل بحري' },
};

// ---- UI strings (merged into the main dictionaries under "ims")
const UI = {
  en: {
    loadingSea: 'Loading sea forecast…', loadingMariners: 'Loading mariners forecast…', noData: 'No forecast data available',
    error: 'Error: {msg}', issued: 'Issued', refresh: 'Refresh', to: 'to', na: 'N/A',
    waveHeight: 'Wave height', seaTemp: 'Sea temp', wind: 'Wind', uv: 'UV index', pressure: 'Pressure',
    seaStatus: 'Sea state', visibility: 'Visibility', weather: 'Weather', swell: 'Swell', location: 'Location',
    period: 'Period', validTime: 'Valid time', tableView: 'Table', mapView: 'Map', imsForecast: 'IMS Forecast',
    imsMariners: 'IMS Mariners Forecast', staleCache: 'IMS is unreachable right now - showing the last forecast received',
    staleOld: 'IMS has not published a newer forecast yet',
    titles: { sea: 'Israel Sea Forecast', mariners: 'Mediterranean Sea Forecast', morning: 'Morning', evening: 'Evening' },
    org: 'Israel Meteorological Service',
    uvLevel: { Low: 'Low', Moderate: 'Moderate', High: 'High', 'Very High': 'Very High' },
  },
  he: {
    loadingSea: 'טוען תחזית ים…', loadingMariners: 'טוען תחזית ימאים…', noData: 'אין נתוני תחזית',
    error: 'שגיאה: {msg}', issued: 'פורסם', refresh: 'רענון', to: 'עד', na: 'אין נתון',
    waveHeight: 'גובה גלים', seaTemp: 'טמפ\' מים', wind: 'רוח', uv: 'קרינת UV', pressure: 'לחץ',
    seaStatus: 'מצב הים', visibility: 'ראות', weather: 'מזג אוויר', swell: 'גלי ים (סוול)', location: 'מיקום',
    period: 'תקופה', validTime: 'זמן תקף', tableView: 'טבלה', mapView: 'מפה', imsForecast: 'תחזית השירות המטאורולוגי',
    imsMariners: 'תחזית ימאים - השירות המטאורולוגי', staleCache: 'השירות המטאורולוגי אינו זמין כרגע - מוצגת התחזית האחרונה שהתקבלה',
    staleOld: 'השירות המטאורולוגי טרם פרסם תחזית חדשה',
    titles: { sea: 'תחזית ים לישראל', mariners: 'תחזית לים התיכון', morning: 'בוקר', evening: 'ערב' },
    org: 'השירות המטאורולוגי הישראלי',
    uvLevel: { Low: 'נמוכה', Moderate: 'בינונית', High: 'גבוהה', 'Very High': 'גבוהה מאוד' },
  },
  ru: {
    loadingSea: 'Загрузка морского прогноза…', loadingMariners: 'Загрузка прогноза для моряков…', noData: 'Нет данных прогноза',
    error: 'Ошибка: {msg}', issued: 'Выпущен', refresh: 'Обновить', to: 'до', na: 'н/д',
    waveHeight: 'Высота волн', seaTemp: 'Темп. воды', wind: 'Ветер', uv: 'УФ-индекс', pressure: 'Давление',
    seaStatus: 'Состояние моря', visibility: 'Видимость', weather: 'Погода', swell: 'Зыбь', location: 'Район',
    period: 'Период', validTime: 'Время действия', tableView: 'Таблица', mapView: 'Карта', imsForecast: 'Прогноз IMS',
    imsMariners: 'Прогноз IMS для моряков', staleCache: 'IMS сейчас недоступна — показан последний полученный прогноз',
    staleOld: 'IMS ещё не опубликовала новый прогноз',
    titles: { sea: 'Морской прогноз для Израиля', mariners: 'Прогноз по Средиземному морю', morning: 'утро', evening: 'вечер' },
    org: 'Метеорологическая служба Израиля',
    uvLevel: { Low: 'Низкий', Moderate: 'Умеренный', High: 'Высокий', 'Very High': 'Очень высокий' },
  },
  it: {
    loadingSea: 'Caricamento previsioni del mare…', loadingMariners: 'Caricamento previsioni per naviganti…', noData: 'Nessun dato di previsione',
    error: 'Errore: {msg}', issued: 'Emesso', refresh: 'Aggiorna', to: 'a', na: 'n/d',
    waveHeight: 'Altezza onde', seaTemp: 'Temp. mare', wind: 'Vento', uv: 'Indice UV', pressure: 'Pressione',
    seaStatus: 'Stato del mare', visibility: 'Visibilità', weather: 'Tempo', swell: 'Onda lunga', location: 'Zona',
    period: 'Periodo', validTime: 'Validità', tableView: 'Tabella', mapView: 'Mappa', imsForecast: 'Previsioni IMS',
    imsMariners: 'Previsioni IMS per naviganti', staleCache: "L'IMS non è raggiungibile - mostrata l'ultima previsione ricevuta",
    staleOld: "L'IMS non ha ancora pubblicato una nuova previsione",
    titles: { sea: 'Previsioni del mare per Israele', mariners: 'Previsioni per il Mediterraneo', morning: 'mattina', evening: 'sera' },
    org: 'Servizio meteorologico israeliano',
    uvLevel: { Low: 'Basso', Moderate: 'Moderato', High: 'Alto', 'Very High': 'Molto alto' },
  },
  ar: {
    loadingSea: 'جارٍ تحميل توقعات البحر…', loadingMariners: 'جارٍ تحميل توقعات البحّارة…', noData: 'لا توجد بيانات توقعات',
    error: 'خطأ: {msg}', issued: 'صدرت', refresh: 'تحديث', to: 'حتى', na: 'غير متوفر',
    waveHeight: 'ارتفاع الموج', seaTemp: 'حرارة البحر', wind: 'الرياح', uv: 'مؤشر الأشعة فوق البنفسجية', pressure: 'الضغط',
    seaStatus: 'حالة البحر', visibility: 'مدى الرؤية', weather: 'الطقس', swell: 'الأمواج المتعاقبة', location: 'المنطقة',
    period: 'الفترة', validTime: 'وقت السريان', tableView: 'جدول', mapView: 'خريطة', imsForecast: 'توقعات خدمة الأرصاد',
    imsMariners: 'توقعات البحّارة - خدمة الأرصاد', staleCache: 'خدمة الأرصاد غير متاحة حاليًا - تُعرض آخر توقعات وصلت',
    staleOld: 'لم تنشر خدمة الأرصاد توقعات أحدث بعد',
    titles: { sea: 'توقعات البحر لإسرائيل', mariners: 'توقعات البحر المتوسط', morning: 'صباحًا', evening: 'مساءً' },
    org: 'خدمة الأرصاد الجوية الإسرائيلية',
    uvLevel: { Low: 'منخفض', Moderate: 'متوسط', High: 'مرتفع', 'Very High': 'مرتفع جدًا' },
  },
};

// Forecast locations (sea forecast + mariners forecast). English and Hebrew come from IMS itself.
const LOCATIONS = {
  en: {},
  he: { 'Northern Coast': 'חוף צפוני', 'Central Coast': 'חוף מרכזי', 'Southern Coast': 'חוף דרומי', 'Sea of Galilee': 'כנרת', 'Gulf of Eilat': 'מפרץ אילת', Delta: 'דלתא', 'SouthEast Kritiko': 'דרום-מזרח כרתים', Crusade: 'קרוסייד' },
  ru: { 'Northern Coast': 'Северное побережье', 'Central Coast': 'Центральное побережье', 'Southern Coast': 'Южное побережье', 'Sea of Galilee': 'Кинерет (Галилейское море)', 'Gulf of Eilat': 'Эйлатский залив', Delta: 'Дельта Нила', 'SouthEast Kritiko': 'Юго-восток Критского моря', Crusade: 'Левант (Crusade)' },
  it: { 'Northern Coast': 'Costa settentrionale', 'Central Coast': 'Costa centrale', 'Southern Coast': 'Costa meridionale', 'Sea of Galilee': 'Mare di Galilea', 'Gulf of Eilat': 'Golfo di Eilat', Delta: 'Delta del Nilo', 'SouthEast Kritiko': 'Mar di Creta sud-orientale', Crusade: 'Levante (Crusade)' },
  ar: { 'Northern Coast': 'الساحل الشمالي', 'Central Coast': 'الساحل الأوسط', 'Southern Coast': 'الساحل الجنوبي', 'Sea of Galilee': 'بحيرة طبريا', 'Gulf of Eilat': 'خليج إيلات', Delta: 'دلتا النيل', 'SouthEast Kritiko': 'جنوب شرق بحر كريت', Crusade: 'المشرق (Crusade)' },
};

// ---- warnings
// Warning sentences. Placeholders: {level} {type} {where} {when} {time} {from} {to} {date} {d1} {t1} {d2} {t2} {list}
const WARN = {
  en: {
    level: { yellow: 'Yellow warning', orange: 'Orange warning', red: 'Red warning', info: 'Notice' },
    early: { yellow: 'Yellow early warning', orange: 'Orange early warning', red: 'Red early warning', info: 'Notice' },
    zones: { seaGroup: 'Sea areas ({list})', sea_north: 'north', sea_center: 'center', sea_south: 'south', eilat: 'Gulf of Eilat & Arava', kinneret: 'Sea of Galilee', north: 'North', center: 'Center', south: 'South' },
    cat: { sea: 'Sea', aviation: 'Aviation', general: 'Land' }, upcoming: 'Upcoming',
    validUntil: 'valid until {time}', validFromTo: 'valid {from} – {to}',
    sentence: '{level} for {type} {where}, {when}.',
    wholeCountry: 'across the whole country', inZones: 'in {list}', and: 'and',
    sameDay: 'on {date} from {from} to {to} (local time)', multiDay: 'from {d1} {t1} to {d2} {t2} (local time)', untilOnly: 'until {d2} {t2} (local time)',
    seaCount: '{n} sea', source: 'Source: Israel Meteorological Service (IMS)', original: 'Original IMS text',
    types: { 2: 'Strong winds', 3: 'High sea - swimming danger', 4: 'High sea', 5: 'Flash floods', 6: 'Snow', 7: 'Flooding', 8: 'Heat stress', 9: 'Frost', 10: 'Fire danger', 11: 'Thunderstorms', 12: 'Reduced visibility', 13: 'Turbulence', 14: 'Wind shear', 15: 'Aircraft icing', 16: 'Elevated burning index', 33: 'Heat wave', 35: 'Volcanic ash', 39: 'Low cloud ceiling', 40: 'Mountain waves', 41: 'Radioactive or chemical cloud', 42: 'Mountains obscured by cloud', 51: 'News flash', 53: 'Significant precipitation', 54: 'Extreme temperatures' },
  },
  he: {
    level: { yellow: 'אזהרה צהובה', orange: 'אזהרה כתומה', red: 'אזהרה אדומה', info: 'הודעה' },
    early: { yellow: 'התרעה מוקדמת צהובה', orange: 'התרעה מוקדמת כתומה', red: 'התרעה מוקדמת אדומה', info: 'הודעה' },
    zones: { seaGroup: 'אזורי הים ({list})', sea_north: 'צפון', sea_center: 'מרכז', sea_south: 'דרום', eilat: 'מפרץ אילת והערבה', kinneret: 'הכנרת', north: 'צפון', center: 'מרכז', south: 'דרום' },
    cat: { sea: 'ים', aviation: 'תעופה', general: 'יבשה' }, upcoming: 'צפויה',
    validUntil: 'בתוקף עד {time}', validFromTo: 'בתוקף מ-{from} עד {to}',
    sentence: '{level} מפני {type} {where}, {when}.',
    wholeCountry: 'בכל רחבי הארץ', inZones: '{list}', and: 'ו',
    sameDay: 'ב-{date} בין השעות {from} ל-{to} (שעון מקומי)', multiDay: 'מ-{d1} בשעה {t1} עד {d2} בשעה {t2} (שעון מקומי)', untilOnly: 'עד {d2} בשעה {t2} (שעון מקומי)',
    seaCount: '{n} ים', source: 'מקור: השירות המטאורולוגי (IMS)', original: 'נוסח השירות המטאורולוגי',
    types: { 2: 'רוחות חזקות', 3: 'ים גבוה ומסוכן לרחצה', 4: 'ים גבוה', 5: 'שיטפונות', 6: 'שלג', 7: 'הצפות', 8: 'עומס חום', 9: 'קרה', 10: 'סכנת שריפות', 11: 'סופות רעמים', 12: 'ראות מוגבלת', 13: 'מערבולות אוויר', 14: 'גזירת רוח', 15: 'הצטברות קרח על כלי טיס', 16: 'מדד דליקוּת גבוה', 33: 'גל חום', 35: 'אפר וולקני', 39: 'בסיס עננים נמוך', 40: 'גלי הרים', 41: 'ענן רדיואקטיבי או כימי', 42: 'הרים מכוסים בעננים', 51: 'מבזק', 53: 'כמויות גשם משמעותיות', 54: 'טמפרטורות קיצוניות' },
  },
  ru: {
    level: { yellow: 'Жёлтое предупреждение', orange: 'Оранжевое предупреждение', red: 'Красное предупреждение', info: 'Сообщение' },
    early: { yellow: 'Жёлтое заблаговременное предупреждение', orange: 'Оранжевое заблаговременное предупреждение', red: 'Красное заблаговременное предупреждение', info: 'Сообщение' },
    zones: { seaGroup: 'Морские районы ({list})', sea_north: 'север', sea_center: 'центр', sea_south: 'юг', eilat: 'Эйлатский залив и Арава', kinneret: 'Кинерет', north: 'Север', center: 'Центр', south: 'Юг' },
    cat: { sea: 'Море', aviation: 'Авиация', general: 'Суша' }, upcoming: 'Ожидается',
    validUntil: 'действует до {time}', validFromTo: 'действует с {from} до {to}',
    sentence: '{level}: {type} {where}, {when}.',
    wholeCountry: 'по всей стране', inZones: 'в районах: {list}', and: 'и',
    sameDay: '{date} с {from} до {to} (местное время)', multiDay: 'с {d1} {t1} до {d2} {t2} (местное время)', untilOnly: 'до {d2} {t2} (местное время)',
    seaCount: '{n} море', source: 'Источник: Метеослужба Израиля (IMS)', original: 'Исходный текст IMS',
    types: { 2: 'Сильный ветер', 3: 'Высокие волны — опасно купаться', 4: 'Высокие волны', 5: 'Внезапные паводки', 6: 'Снег', 7: 'Подтопления', 8: 'Тепловой стресс', 9: 'Заморозки', 10: 'Пожароопасность', 11: 'Грозы', 12: 'Ухудшение видимости', 13: 'Турбулентность', 14: 'Сдвиг ветра', 15: 'Обледенение воздушных судов', 16: 'Высокий индекс горимости', 33: 'Волна жары', 35: 'Вулканический пепел', 39: 'Низкая облачность', 40: 'Горные волны', 41: 'Радиоактивное или химическое облако', 42: 'Горы закрыты облаками', 51: 'Экстренное сообщение', 53: 'Значительные осадки', 54: 'Экстремальные температуры' },
  },
  it: {
    level: { yellow: 'Allerta gialla', orange: 'Allerta arancione', red: 'Allerta rossa', info: 'Avviso' },
    early: { yellow: 'Preallerta gialla', orange: 'Preallerta arancione', red: 'Preallerta rossa', info: 'Avviso' },
    zones: { seaGroup: 'Zone di mare ({list})', sea_north: 'nord', sea_center: 'centro', sea_south: 'sud', eilat: 'Golfo di Eilat e Arava', kinneret: 'Mare di Galilea', north: 'Nord', center: 'Centro', south: 'Sud' },
    cat: { sea: 'Mare', aviation: 'Aviazione', general: 'Terra' }, upcoming: 'Prevista',
    validUntil: 'valida fino al {time}', validFromTo: 'valida dal {from} al {to}',
    sentence: '{level} per {type} {where}, {when}.',
    wholeCountry: 'su tutto il paese', inZones: 'nelle zone: {list}', and: 'e',
    sameDay: 'il {date} dalle {from} alle {to} (ora locale)', multiDay: 'dal {d1} ore {t1} al {d2} ore {t2} (ora locale)', untilOnly: 'fino al {d2} ore {t2} (ora locale)',
    seaCount: '{n} mare', source: 'Fonte: Servizio meteorologico israeliano (IMS)', original: 'Testo originale IMS',
    types: { 2: 'Vento forte', 3: 'Mare agitato - pericolo per la balneazione', 4: 'Mare agitato', 5: 'Piene improvvise', 6: 'Neve', 7: 'Allagamenti', 8: 'Stress da calore', 9: 'Gelate', 10: 'Pericolo incendi', 11: 'Temporali', 12: 'Visibilità ridotta', 13: 'Turbolenza', 14: 'Wind shear', 15: 'Formazione di ghiaccio sugli aerei', 16: 'Indice di combustibilità elevato', 33: 'Ondata di calore', 35: 'Cenere vulcanica', 39: 'Nubi basse', 40: 'Onde orografiche', 41: 'Nube radioattiva o chimica', 42: 'Rilievi coperti da nubi', 51: 'Notizia flash', 53: 'Precipitazioni significative', 54: 'Temperature estreme' },
  },
  ar: {
    level: { yellow: 'تحذير أصفر', orange: 'تحذير برتقالي', red: 'تحذير أحمر', info: 'إشعار' },
    early: { yellow: 'إنذار مبكر أصفر', orange: 'إنذار مبكر برتقالي', red: 'إنذار مبكر أحمر', info: 'إشعار' },
    zones: { seaGroup: 'المناطق البحرية ({list})', sea_north: 'الشمال', sea_center: 'الوسط', sea_south: 'الجنوب', eilat: 'خليج إيلات والعربة', kinneret: 'بحيرة طبريا', north: 'الشمال', center: 'الوسط', south: 'الجنوب' },
    cat: { sea: 'بحر', aviation: 'طيران', general: 'يابسة' }, upcoming: 'متوقع',
    validUntil: 'ساري حتى {time}', validFromTo: 'ساري من {from} حتى {to}',
    sentence: '{level} من {type} {where}، {when}.',
    wholeCountry: 'في جميع أنحاء البلاد', inZones: 'في {list}', and: 'و',
    sameDay: 'يوم {date} من الساعة {from} حتى {to} (بالتوقيت المحلي)', multiDay: 'من {d1} الساعة {t1} حتى {d2} الساعة {t2} (بالتوقيت المحلي)', untilOnly: 'حتى {d2} الساعة {t2} (بالتوقيت المحلي)',
    seaCount: '{n} بحر', source: 'المصدر: خدمة الأرصاد الجوية الإسرائيلية (IMS)', original: 'النص الأصلي لخدمة الأرصاد',
    types: { 2: 'رياح قوية', 3: 'بحر عالي الموج - خطر السباحة', 4: 'بحر عالي الموج', 5: 'سيول مفاجئة', 6: 'ثلج', 7: 'فيضانات', 8: 'إجهاد حراري', 9: 'صقيع', 10: 'خطر حرائق', 11: 'عواصف رعدية', 12: 'تدني مدى الرؤية', 13: 'اضطرابات هوائية', 14: 'قص الرياح', 15: 'تراكم الجليد على الطائرات', 16: 'مؤشر اشتعال مرتفع', 33: 'موجة حر', 35: 'رماد بركاني', 39: 'سحب منخفضة', 40: 'أمواج جبلية', 41: 'سحابة مشعة أو كيميائية', 42: 'جبال تحجبها السحب', 51: 'خبر عاجل', 53: 'أمطار غزيرة', 54: 'درجات حرارة متطرفة' },
  },
};

export const IMS_DICTS = Object.fromEntries(
  ['en', 'he', 'ru', 'it', 'ar'].map((l) => [l, { ...UI[l], locations: LOCATIONS[l], warn: WARN[l] }])
);

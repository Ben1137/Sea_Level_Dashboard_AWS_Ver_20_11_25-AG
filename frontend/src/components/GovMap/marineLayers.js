/**
 * Marine overlay layers from the GovMap catalog, shown in the GovMap tab's layer panel.
 *
 * `id` is the GovMap catalog id (the number GovMap puts in ?lay=… and that
 * govmap.setVisibleLayers() expects). Each id was checked against govmap.gov.il
 * on 06.12.2026 by opening https://www.govmap.gov.il/?lay=<id> and reading the layer title.
 * `source` is the layer's name in GovMap (Hebrew), kept for reference and for the Hebrew UI.
 * Labels for the other languages live in the i18n dictionaries under `govmapLayers.layers.<key>`.
 */

export const MARINE_LAYER_GROUPS = [
  {
    key: 'boundaries',
    layers: [
      { id: '34', key: 'eezCyprus', source: "נק' גבול מים כלכליים בלעדיים ישראל – קפריסין" },
      { id: '33', key: 'northBoundary', source: "נק' גבול צפוני של אזורים ימיים של ישראל" },
    ],
  },
  {
    key: 'bathymetry',
    layers: [
      { id: '222473', key: 'depthPoints', source: 'נקודות עומק במטרים' },
      { id: '220035', key: 'depthContours', source: 'קווי עומק' },
      { id: '57', key: 'line100', source: 'קו 100 מטרים' },
      { id: '58', key: 'line300', source: 'קו 300 מטרים' },
      { id: '56', key: 'coastline', source: 'קו החוף 0.75' },
    ],
  },
  {
    key: 'navigation',
    layers: [
      { id: '77', key: 'route', source: 'נתיב הפלגה מומלץ' },
      { id: '39', key: 'lights', source: 'אורות ומגדלורים' },
      { id: '43', key: 'buoys', source: 'מצופים' },
      { id: '76', key: 'anchorage', source: 'אזורי עגינה' },
      { id: '220942', key: 'wrecks', source: 'אוניות טבועות' },
      { id: '216709', key: 'ntmPoints', source: 'Notices to Mariners - הודעות לימאים/משיטים - נקודות' },
      { id: '240580', key: 'ntmAreas', source: 'Notices to Mariners - הודעות לימאים/משיטים - אזורים' },
    ],
  },
  {
    key: 'restricted',
    layers: [
      { id: '217147', key: 'noFishing', source: 'אזורים אסורים לדיג' },
      { id: '217345', key: 'noTrawling', source: 'אזורים אסורים לדיג מכמורת' },
      { id: '62', key: 'closedAreas', source: 'אזורים סגורים' },
      { id: '232192', key: 'order100', source: 'צו 100 שטחים סגורים בים - 2026' },
    ],
  },
  {
    key: 'monitoring',
    layers: [
      // Off by default: our own station markers already show the gauges
      { id: '42', key: 'seaLevelGauges', source: 'מדי מפלס פני הים', defaultOn: false },
      { id: '200549', key: 'tsunami', source: 'צונאמי - אזורי כינוס ברום 10 מטר' },
    ],
  },
];

export const MARINE_LAYER_IDS = MARINE_LAYER_GROUPS.flatMap((g) => g.layers.map((l) => l.id));

/** Layers switched on when a user has not chosen yet (every layer unless it says defaultOn: false). */
export const DEFAULT_VISIBLE_LAYER_IDS = MARINE_LAYER_GROUPS.flatMap((g) => g.layers)
  .filter((l) => l.defaultOn !== false)
  .map((l) => l.id);

const STORAGE_KEY = 'sl.govmapLayers';

/**
 * Layers to show when the map opens. By default every layer except those marked
 * defaultOn: false; a user's own choice is remembered in this browser. A layer added to
 * this list later gets its default even for users who saved a choice before it existed.
 */
export function loadVisibleMarineLayers() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    if (!saved || !Array.isArray(saved.on) || !Array.isArray(saved.known)) return [...DEFAULT_VISIBLE_LAYER_IDS];
    return MARINE_LAYER_IDS.filter((id) => saved.on.includes(id)
      || (!saved.known.includes(id) && DEFAULT_VISIBLE_LAYER_IDS.includes(id)));
  } catch (e) {
    return [...DEFAULT_VISIBLE_LAYER_IDS];
  }
}

export function saveVisibleMarineLayers(ids) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ on: ids, known: MARINE_LAYER_IDS }));
  } catch (e) { /* storage unavailable */ }
}

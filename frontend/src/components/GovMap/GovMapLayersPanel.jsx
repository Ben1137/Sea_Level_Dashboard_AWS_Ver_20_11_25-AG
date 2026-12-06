/**
 * Floating layer picker for the GovMap tab: grouped checkboxes for the marine
 * overlay layers in marineLayers.js. Pure UI — the parent applies the selection to the map.
 */
import React, { useState } from 'react';
import { useI18n } from '../../i18n';
import { MARINE_LAYER_GROUPS, MARINE_LAYER_IDS } from './marineLayers';

const GovMapLayersPanel = ({ visibleLayers, onChange }) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState({});

  const isOn = (id) => visibleLayers.includes(id);
  const label = (layer) => t(`govmapLayers.layers.${layer.key}`);

  const toggleLayer = (id) => {
    onChange(isOn(id) ? visibleLayers.filter((x) => x !== id) : [...visibleLayers, id]);
  };

  const toggleGroup = (group) => {
    const ids = group.layers.map((l) => l.id);
    const allOn = ids.every(isOn);
    onChange(allOn
      ? visibleLayers.filter((x) => !ids.includes(x))
      : [...visibleLayers, ...ids.filter((id) => !isOn(id))]);
  };

  return (
    <div className="govmap-layers">
      <button
        type="button"
        className={`govmap-layers-toggle ${open ? 'is-open' : ''}`}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        title={t('govmapLayers.title')}
      >
        <span aria-hidden="true">☰</span> {t('govmapLayers.title')}
        {visibleLayers.length > 0 && <span className="govmap-layers-count">{visibleLayers.length}</span>}
      </button>

      {open && (
        <div className="govmap-layers-panel" role="dialog" aria-label={t('govmapLayers.title')}>
          <div className="govmap-layers-actions">
            <button type="button" onClick={() => onChange([...MARINE_LAYER_IDS])}>{t('govmapLayers.showAll')}</button>
            <button type="button" onClick={() => onChange([])} disabled={!visibleLayers.length}>{t('govmapLayers.clear')}</button>
          </div>

          {MARINE_LAYER_GROUPS.map((group) => {
            const ids = group.layers.map((l) => l.id);
            const onCount = ids.filter(isOn).length;
            return (
              <fieldset key={group.key} className="govmap-layers-group">
                <legend>
                  <input
                    type="checkbox"
                    aria-label={t(`govmapLayers.groups.${group.key}`)}
                    checked={onCount === ids.length}
                    ref={(el) => { if (el) el.indeterminate = onCount > 0 && onCount < ids.length; }}
                    onChange={() => toggleGroup(group)}
                  />
                  <button
                    type="button"
                    className="govmap-layers-group-toggle"
                    onClick={() => setCollapsed((c) => ({ ...c, [group.key]: !c[group.key] }))}
                    aria-expanded={!collapsed[group.key]}
                  >
                    {t(`govmapLayers.groups.${group.key}`)}
                    <span className="govmap-layers-group-count">{onCount}/{ids.length}</span>
                    <span aria-hidden="true" className="govmap-layers-chevron">{collapsed[group.key] ? '▸' : '▾'}</span>
                  </button>
                </legend>
                {!collapsed[group.key] && group.layers.map((layer) => (
                  <label key={layer.id} className="govmap-layers-item" title={layer.source}>
                    <input type="checkbox" checked={isOn(layer.id)} onChange={() => toggleLayer(layer.id)} />
                    <span>{label(layer)}</span>
                  </label>
                ))}
              </fieldset>
            );
          })}
          <div className="govmap-layers-source">{t('govmapLayers.source')}</div>
        </div>
      )}
    </div>
  );
};

export default GovMapLayersPanel;

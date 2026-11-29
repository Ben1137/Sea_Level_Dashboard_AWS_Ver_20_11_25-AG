/**
 * Default page scale — the dashboard is laid out for a large screen, and at 100% it looks too big on a
 * normal desktop (users zoomed the browser to 67%). We apply that scale ourselves with CSS `zoom` on
 * <html>, on desktop widths only:
 *
 *   window ≥ 1600 px → REACT_APP_UI_SCALE (default 0.67)
 *   window 1200–1599 → 0.8 (or REACT_APP_UI_SCALE if larger)
 *   smaller (tablets, phones) → 1 (unchanged)
 *
 * Canvas/map widgets (Chart.js, its zoom plugin, Leaflet, GovMap) compute mouse positions as if there
 * were no CSS zoom, so their containers are wrapped in <NativeScale>, which undoes the zoom for that
 * subtree (net zoom 1) — clicks, hover, box-select and wheel-zoom land exactly under the cursor. Chart
 * fonts are multiplied by the scale so the chart text matches the rest of the page.
 *
 * CSS `vh` units shrink with zoom, so full-height layouts use vh() below.
 */
import React, { useEffect, useState } from 'react';

const parsed = parseFloat(process.env.REACT_APP_UI_SCALE);
const LARGE = Number.isFinite(parsed) && parsed >= 0.4 && parsed <= 1.5 ? parsed : 0.67;

const pick = (width) => {
  if (width >= 1600) return LARGE;
  if (width >= 1200) return Math.max(LARGE, 0.8);
  return 1;
};

let current = 1;
const listeners = new Set();

export const getUiScale = () => current;

export function applyUiScale() {
  const next = pick(window.innerWidth);
  const root = document.documentElement;
  root.style.zoom = next === 1 ? '' : String(next);
  root.style.setProperty('--ui-scale', String(next));
  if (next !== current) {
    current = next;
    listeners.forEach((fn) => fn(current));
  }
  return current;
}

export function installUiScale() {
  applyUiScale();
  let t = null;
  window.addEventListener('resize', () => {
    clearTimeout(t);
    t = setTimeout(applyUiScale, 150);
  });
}

/** Current scale; re-renders the component when it changes (window resized across a breakpoint). */
export function useUiScale() {
  const [scale, setScale] = useState(current);
  useEffect(() => {
    listeners.add(setScale);
    setScale(current);
    return () => listeners.delete(setScale);
  }, []);
  return scale;
}

/** A height in viewport units that stays correct under the page zoom, e.g. vh(90) → "calc(90vh / …)". */
export const vh = (n, minus = '') => `calc(${n}vh / var(--ui-scale, 1)${minus ? ` - ${minus}` : ''})`;

/** Undo the page zoom for a canvas / map subtree (fills its parent). */
export function NativeScale({ children, style, className, ...rest }) {
  const scale = useUiScale();
  return (
    <div className={className} {...rest}
         style={{ width: '100%', height: '100%', position: 'relative', ...(scale !== 1 ? { zoom: 1 / scale } : {}), ...style }}>
      {children}
    </div>
  );
}

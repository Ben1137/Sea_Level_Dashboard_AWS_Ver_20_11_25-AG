import React, { useRef, useEffect, useState } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  TimeScale,
  Decimation,
  Filler
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import zoomPlugin from 'chartjs-plugin-zoom';
import 'chartjs-adapter-date-fns';
import { sunEvents } from '../../utils/sunTimes';
import { useUiScale } from '../../utils/uiScale';
import { useI18n } from '../../i18n';

const SUN_MAX_SPAN_DAYS = 31;   // more than a month of markers is clutter — zoom in to see them

/** Draws a small sun with an up (sunrise) or down (sunset) arrow. */
function drawSun(ctx, x, y, rising) {
  ctx.save();
  ctx.fillStyle = '#FDB813';
  ctx.strokeStyle = '#FDB813';
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.arc(x, y, 4, Math.PI, 0);           // half sun on the horizon
  ctx.fill();
  ctx.beginPath();
  ctx.moveTo(x - 7, y + 0.5);
  ctx.lineTo(x + 7, y + 0.5);              // horizon
  for (const a of [-150, -120, -90, -60, -30]) {   // rays
    const r = (a * Math.PI) / 180;
    ctx.moveTo(x + Math.cos(r) * 5.5, y + Math.sin(r) * 5.5);
    ctx.lineTo(x + Math.cos(r) * 7.5, y + Math.sin(r) * 7.5);
  }
  ctx.stroke();
  ctx.beginPath();                         // arrow
  const ay = y + 4;
  if (rising) { ctx.moveTo(x - 3, ay + 3); ctx.lineTo(x, ay); ctx.lineTo(x + 3, ay + 3); }
  else { ctx.moveTo(x - 3, ay); ctx.lineTo(x, ay + 3); ctx.lineTo(x + 3, ay); }
  ctx.stroke();
  ctx.restore();
}

/** Chart.js plugin: sunrise/sunset markers at the top of the plot, faint dotted lines through it. */
const sunMarkersPlugin = {
  id: 'sunMarkers',
  afterDatasetsDraw(chart, _args, opts) {
    const events = opts?.events;
    const x = chart.scales?.x;
    if (!events?.length || !x) return;
    const span = x.max - x.min;
    if (!(span > 0) || span > SUN_MAX_SPAN_DAYS * 86400000) return;
    const { top, bottom, left, right } = chart.chartArea;
    const ctx = chart.ctx;
    const k = opts.scale || 1;   // page scale (utils/uiScale.js) — icons and text match the page
    ctx.save();
    ctx.setLineDash([2, 4]);
    ctx.lineWidth = 1;
    events.forEach((e) => {
      const t = e.time.getTime();
      if (t < x.min || t > x.max) return;
      const px = x.getPixelForValue(t);
      if (px < left || px > right) return;
      ctx.strokeStyle = e.type === 'sunrise' ? 'rgba(253, 184, 19, 0.28)' : 'rgba(255, 140, 60, 0.28)';
      ctx.beginPath();
      ctx.moveTo(px, top + 20 * k);
      ctx.lineTo(px, bottom);
      ctx.stroke();
    });
    ctx.setLineDash([]);
    events.forEach((e) => {
      const t = e.time.getTime();
      if (t < x.min || t > x.max) return;
      const px = x.getPixelForValue(t);
      if (px < left || px > right) return;
      ctx.save();                                   // in the y-axis headroom (grace) above the data
      ctx.translate(px, top + 10 * k);
      ctx.scale(k, k);
      drawSun(ctx, 0, 0, e.type === 'sunrise');
      ctx.restore();
    });
    ctx.fillStyle = 'rgba(253, 184, 19, 0.85)';
    ctx.font = `${10 * k}px "Segoe UI", sans-serif`;
    ctx.textAlign = 'right';
    ctx.fillText(`${opts.label || 'sunrise ↑ / sunset ↓'} · ${opts.stationLabel || opts.station}`, right - 4 * k, bottom - 6 * k);
    ctx.restore();
  },
};

// 1. Register Chart.js components including zoom plugin
ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  TimeScale,
  Decimation,
  Filler,
  zoomPlugin
);

// 2. Global Styling for "Dark Mode"
ChartJS.defaults.color = '#94a3b8'; // Slate-400 text
ChartJS.defaults.borderColor = 'rgba(255, 255, 255, 0.05)'; // Subtle grid lines
ChartJS.defaults.font.family = "'Segoe UI', Tahoma, Geneva, Verdana, sans-serif";

/**
 * SeaLevelChart Component
 *
 * A Chart.js-based chart component for visualizing sea level data with:
 * - Responsive legend positioning (mobile vs desktop)
 * - Performance optimization with decimation
 * - Support for multiple stations
 * - Prediction lines (Kalman, Ensemble, ARIMA, Prophet)
 * - Anomaly highlighting
 * - Trendlines and rolling averages
 */
const SeaLevelChart = React.forwardRef(({
  data,
  activeStations = [], // eslint-disable-line no-unused-vars
  isMobile = false,
  isFullscreen = false, // eslint-disable-line no-unused-vars
  onPointClick = null,
  boxSelect = false,       // calibration editor: drag a box / click to select samples
  onBoxSelect = null,
  xRange = null,           // { min, max } (ms) — calibration editor focuses on the correction window
  sunStation = null,       // station whose sunrise/sunset is marked (null = off)
}, ref) => {
  const chartRef = useRef(null);
  const uiScale = useUiScale();
  const { t, stationName, dateLocale, locale } = useI18n();                 // page zoom; the chart itself renders at net zoom 1
  const fs = (n) => n * uiScale;                // font/size in page-scaled pixels
  const [windowWidth, setWindowWidth] = useState(window.innerWidth);
  const drag = useRef(null);
  const [dragRect, setDragRect] = useState(null);

  // --- Calibration editor: box / click selection (pointer events → chart units) ---------------
  const toChart = (clientX, clientY) => {
    const chart = chartRef.current;
    if (!chart?.canvas || !chart.scales?.x || !chart.scales?.y) return null;
    const r = chart.canvas.getBoundingClientRect();
    const px = clientX - r.left;
    const py = clientY - r.top;
    return { px, py, x: chart.scales.x.getValueForPixel(px), y: chart.scales.y.getValueForPixel(py) };
  };

  const onPointerDown = (e) => {
    if (!boxSelect || !onBoxSelect || e.button > 0) return;
    const p = toChart(e.clientX, e.clientY);
    if (!p) return;
    drag.current = { start: p, additive: e.shiftKey, toggle: e.ctrlKey || e.metaKey };
    e.currentTarget.setPointerCapture?.(e.pointerId);
    setDragRect({ left: p.px, top: p.py, width: 0, height: 0 });
  };

  const onPointerMove = (e) => {
    if (!drag.current) return;
    const p = toChart(e.clientX, e.clientY);
    if (!p) return;
    const s = drag.current.start;
    setDragRect({ left: Math.min(s.px, p.px), top: Math.min(s.py, p.py),
                  width: Math.abs(p.px - s.px), height: Math.abs(p.py - s.py) });
  };

  const onPointerUp = (e) => {
    const d = drag.current;
    drag.current = null;
    setDragRect(null);
    if (!d) return;
    const p = toChart(e.clientX, e.clientY) || d.start;
    const s = d.start;
    if (Math.abs(p.px - s.px) < 4 && Math.abs(p.py - s.py) < 4) {
      // A click: nearest sample within ~8 px in time
      const chart = chartRef.current;
      const msPerPx = chart ? Math.abs(chart.scales.x.getValueForPixel(s.px + 1) - chart.scales.x.getValueForPixel(s.px)) : 0;
      onBoxSelect({ click: true, x: s.x, maxDistanceMs: msPerPx * 8 || Infinity, additive: d.additive, toggle: d.toggle });
      return;
    }
    onBoxSelect({ xMin: s.x, xMax: p.x, yMin: s.y, yMax: p.y, additive: d.additive, toggle: d.toggle });
  };

  // Calculate total data points across all datasets
  const totalDataPoints = React.useMemo(() => {
    if (!data || !data.datasets || data.datasets.length === 0) return 0;
    return data.datasets.reduce((sum, dataset) => {
      return sum + (Array.isArray(dataset.data) ? dataset.data.length : 0);
    }, 0);
  }, [data]);

  // Expose chart ref to parent component
  React.useImperativeHandle(ref, () => ({
    exportAsImage: () => {
      if (chartRef.current && chartRef.current.canvas) {
        const canvas = chartRef.current.canvas;
        const url = canvas.toDataURL('image/png');
        return url;
      }
      return null;
    },
    getChart: () => chartRef.current
  }));

  // 3. Smart Resize Listener (Moves Legend on Mobile)
  useEffect(() => {
    const handleResize = () => {
      setWindowWidth(window.innerWidth);
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  // Determine if mobile based on window width
  const isMobileView = windowWidth < 768;

  // Dynamic decimation configuration based on data point count
  // For 3 days at 1-minute intervals = 4,320 points
  // For 7 days at 1-minute intervals = 10,080 points
  const decimationConfig = React.useMemo(() => {
    let config;
    // Disable decimation for small datasets (up to 10,000 points)
    if (totalDataPoints <= 10000) {
      config = {
        enabled: false
      };
    }
    // For medium datasets (10,000 - 50,000 points), use high sample count
    else if (totalDataPoints <= 50000) {
      config = {
        enabled: true,
        algorithm: 'lttb',
        samples: 5000
      };
    }
    // For large datasets (>50,000 points), use moderate decimation
    else {
      config = {
        enabled: true,
        algorithm: 'lttb',
        samples: 8000
      };
    }
    return config;
  }, [totalDataPoints]);

  // Sunrise/sunset events over the data's time range (drawn only when ≤ 31 days are visible)
  const sunMarkers = React.useMemo(() => {
    if (!sunStation || !data?.datasets?.length) return [];
    let lo = Infinity;
    let hi = -Infinity;
    data.datasets.forEach((ds) => (ds.data || []).forEach((p) => {
      const t = p?.x instanceof Date ? p.x.getTime() : new Date(p?.x).getTime();
      if (Number.isFinite(t)) { if (t < lo) lo = t; if (t > hi) hi = t; }
    }));
    if (!Number.isFinite(lo) || hi - lo > 400 * 86400000) return [];
    return sunEvents(new Date(lo), new Date(hi), sunStation);
  }, [data, sunStation]);

  // 4. Chart Configuration
  const options = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false, // Disable general animation for performance
    interaction: {
      mode: 'nearest',
      axis: 'x',
      intersect: false,
    },
    onClick: (event, elements, chart) => {
      if (boxSelect) return; // the editor handles clicks (point selection)
      try {
        // Prevent event propagation and default behavior
        if (event && event.native) {
          event.native.preventDefault();
          event.native.stopPropagation();
        }

        if (!onPointClick || !elements || elements.length === 0) {
          return;
        }

        // FIX: When multiple datasets exist at the same x-coordinate,
        // Chart.js returns all of them. We need to find the CLOSEST one
        // to the actual mouse cursor position (y-axis distance matters!)
        let closestElement = elements[0];

        if (elements.length > 1) {
          try {
            // Get the click position in pixels with validation
            const rect = chart.canvas.getBoundingClientRect();
            if (!event.native || typeof event.native.clientX !== 'number' || typeof event.native.clientY !== 'number') {
              console.warn('Invalid mouse coordinates');
              return;
            }

            const mouseX = event.native.clientX - rect.left;
            const mouseY = event.native.clientY - rect.top;

            // Find the element with minimum distance to mouse cursor
            let minDistance = Infinity;

            elements.forEach(element => {
              try {
                // Get the element's pixel position on canvas with comprehensive null checks
                const meta = chart.getDatasetMeta(element.datasetIndex);
                if (!meta || !meta.data || !Array.isArray(meta.data)) {
                  return; // Skip this element
                }

                const elementPosition = meta.data[element.index];

                // Validate elementPosition and its coordinates
                if (elementPosition &&
                    typeof elementPosition.x === 'number' &&
                    typeof elementPosition.y === 'number' &&
                    !isNaN(elementPosition.x) &&
                    !isNaN(elementPosition.y)) {
                  const elementX = elementPosition.x;
                  const elementY = elementPosition.y;

                  // Calculate Euclidean distance from mouse to element
                  const distance = Math.sqrt(
                    Math.pow(mouseX - elementX, 2) +
                    Math.pow(mouseY - elementY, 2)
                  );

                  // Update closest element if this one is closer
                  if (distance < minDistance) {
                    minDistance = distance;
                    closestElement = element;
                  }
                }
              } catch (elementError) {
                console.warn('Error processing element:', elementError);
              }
            });
          } catch (distanceError) {
            console.warn('Error calculating distances:', distanceError);
          }
        }

        // Validate closestElement before accessing
        if (!closestElement ||
            typeof closestElement.datasetIndex !== 'number' ||
            typeof closestElement.index !== 'number') {
          return;
        }

        // Use the closest element instead of always using elements[0]
        const datasetIndex = closestElement.datasetIndex;
        const dataIndex = closestElement.index;

        // Validate dataset exists
        if (!chart.data || !chart.data.datasets || !chart.data.datasets[datasetIndex]) {
          return;
        }

        const dataset = chart.data.datasets[datasetIndex];

        // Validate point exists
        if (!dataset.data || !dataset.data[dataIndex]) {
          return;
        }

        const point = dataset.data[dataIndex];

        // Validate point data
        if (!point || typeof point.x === 'undefined' || typeof point.y === 'undefined') {
          return;
        }

        // Only allow clicking on station data (not predictions, anomalies, trendlines, etc.)
        const label = dataset.label || '';
        const isStationData = !label.includes('Kalman') &&
                             !label.includes('Ensemble') &&
                             !label.includes('ARIMA') &&
                             !label.includes('Prophet') &&
                             !label.includes('Trendline') &&
                             !label.includes('Avg') &&
                             !label.includes('Anomalies') &&
                             !label.includes('Selected Points') &&
                             !label.includes('Connection Line') &&
                             !label.includes('Editor') &&
                             !label.includes(' tides') &&
                             !label.includes('Corrected') &&
                             !label.includes('Reference') &&
                             !label.includes('CI');

        if (isStationData) {
          onPointClick({
            x: point.x,
            y: point.y,
            station: dataset.label,
            timestamp: point.x,
            pointIndex: dataIndex,
            traceIndex: datasetIndex,
            fullData: dataset
          });
        }
      } catch (error) {
        console.error('Error in chart click handler:', error);
      }
    },
    plugins: {
      zoom: {
        pan: {
          enabled: !boxSelect, // dragging selects samples in the editor
          mode: 'xy',
          modifierKey: null, // No need to hold a key
        },
        zoom: {
          wheel: {
            enabled: true,
            speed: 0.1,
          },
          pinch: {
            enabled: true,
          },
          mode: 'xy',
        },
        // No limits - allow panning to see predictions in future dates
      },
      decimation: decimationConfig,
      sunMarkers: { events: sunMarkers, station: sunStation, stationLabel: sunStation ? stationName(sunStation) : '',
                    label: t('chart.sunLegend'), scale: uiScale },
      legend: {
        position: isMobileView || isMobile ? 'bottom' : 'top', // UX WIN: Moves legend below chart on mobile
        align: 'start',
        labels: {
          // station names in the interface language (dataset labels stay the API names)
          generateLabels: (chart) => ChartJS.defaults.plugins.legend.labels.generateLabels(chart)
            .map((item) => ({ ...item, text: stationName(item.text) })),
          boxWidth: fs(10),
          usePointStyle: true,
          color: '#e2e8f0', // High contrast text
          padding: fs(20),
          font: {
            size: fs(isMobileView ? 10 : 12)
          }
        },
      },
      tooltip: {
        backgroundColor: 'rgba(15, 23, 42, 0.95)', // Deep blue background
        titleColor: '#f8fafc',
        bodyColor: '#cbd5e1',
        borderColor: 'rgba(56, 189, 248, 0.3)', // Cyan border glow
        borderWidth: 1,
        padding: fs(12),
        boxPadding: fs(4),
        titleFont: { size: fs(12) },
        bodyFont: { size: fs(12) },
        displayColors: true,
        callbacks: {
          label: function (context) {
            let label = stationName(context.dataset.label || '');
            if (label) {
              label += ': ';
            }
            if (context.parsed.y !== null && context.parsed.y !== undefined && typeof context.parsed.y === 'number' && !isNaN(context.parsed.y)) {
              label += context.parsed.y.toFixed(3) + ' m';
            }
            return label;
          },
          title: function (context) {
            if (context[0] && context[0].parsed.x) {
              const date = new Date(context[0].parsed.x);
              return date.toLocaleString(locale, {
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
              });
            }
            return '';
          }
        },
      },
    },
    scales: {
      x: {
        type: 'time',
        adapters: { date: { locale: dateLocale } },   // month / day names in the interface language
        ...(xRange ? { min: xRange.min, max: xRange.max } : {}),
        time: {
          // Fixed daily ticks for the overview; automatic (hours/minutes) when focused on a window
          unit: xRange ? undefined : 'day',
          displayFormats: {
            hour: 'HH:mm',
            day: 'MMM dd',
            week: 'MMM dd',
            month: 'MMM yyyy'
          },
        },
        grid: {
          display: false, // Cleaner look
          color: 'rgba(255, 255, 255, 0.05)'
        },
        ticks: {
          source: 'auto',
          maxRotation: isMobileView ? 45 : 0,
          autoSkip: true,
          color: '#94a3b8',
          font: {
            size: fs(isMobileView ? 9 : 11)
          }
        },
      },
      y: {
        beginAtZero: false, // Sea level can be negative relative to reference
        grace: sunStation ? '12%' : 0, // headroom for the sunrise/sunset icons
        title: {
          display: !isMobileView,
          text: t('chart.axis'),
          color: '#94a3b8',
          font: { size: fs(12) }
        },
        grid: {
          color: 'rgba(255, 255, 255, 0.05)' // Very subtle horizontal lines
        },
        ticks: {
          color: '#94a3b8',
          font: {
            size: fs(isMobileView ? 9 : 11)
          }
        }
      },
    },
  };

  // Fallback for empty or invalid data
  if (!data || !data.datasets || data.datasets.length === 0) {
    return (
      <div className="chart-container" style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: '#94a3b8'
      }}>
        <p>No data available to display</p>
      </div>
    );
  }

  return (
    <div
      className="chart-container"
      style={{ position: 'relative', height: '100%', width: '100%',
               // undo the page zoom here: Chart.js, its zoom plugin and the box selection read mouse
               // positions without knowing about CSS zoom (utils/uiScale.js)
               ...(uiScale !== 1 ? { zoom: 1 / uiScale } : {}),
               cursor: boxSelect ? 'crosshair' : undefined, touchAction: boxSelect ? 'none' : undefined }}
      onPointerDown={boxSelect ? onPointerDown : undefined}
      onPointerMove={boxSelect ? onPointerMove : undefined}
      onPointerUp={boxSelect ? onPointerUp : undefined}
      onPointerCancel={boxSelect ? () => { drag.current = null; setDragRect(null); } : undefined}
      data-testid="sea-level-chart"
      dir="ltr"
    >
      <Line ref={chartRef} data={data} options={options} plugins={[sunMarkersPlugin]} />
      {dragRect && (
        <div aria-hidden="true" style={{
          position: 'absolute', left: dragRect.left, top: dragRect.top, width: dragRect.width, height: dragRect.height,
          border: '1px dashed #ffb454', background: 'rgba(255, 180, 84, 0.12)', pointerEvents: 'none',
        }} />
      )}
    </div>
  );
});

SeaLevelChart.displayName = 'SeaLevelChart';

export default SeaLevelChart;

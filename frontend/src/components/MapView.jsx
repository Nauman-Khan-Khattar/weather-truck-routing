import { useEffect, useRef } from 'react';
import L from 'leaflet';
import iconUrl from 'leaflet/dist/images/marker-icon.png';
import iconRetinaUrl from 'leaflet/dist/images/marker-icon-2x.png';
import shadowUrl from 'leaflet/dist/images/marker-shadow.png';
import { LEVELS, ROUTE_COLORS, formatTime } from '../risk.js';

// Bundlers move Leaflet's marker images, so point the default icon at them.
L.Icon.Default.mergeOptions({ iconUrl, iconRetinaUrl, shadowUrl });

const METERS_PER_DEGREE = 111_320;

function checkpointHtml(route, cp) {
  return (
    `<b>${route.name}</b> · mile ${cp.mile}<br>` +
    `ETA ${formatTime(cp.eta)}<br>` +
    `<b style="color:${LEVELS[cp.level].color}">${cp.label}</b>: ${cp.reason}<br>` +
    `Wind ${cp.wind_mph} mph (gusts ${cp.gust_mph}) · Rain ${cp.rain_in_hr} in/hr · Snow ${cp.snow_in_hr} in/hr · ${cp.temp_f}°F` +
    (cp.beyond_forecast ? '<br><i>Beyond the forecast range; last available hour used.</i>' : '')
  );
}

// The map is drawn with Leaflet directly. React only tells it what changed,
// so moving the slider or picking a route never rebuilds the whole map.
export default function MapView({ plan, selectedId, onSelect, hour, heatVisible }) {
  const holder = useRef(null);
  const map = useRef(null);
  const layers = useRef({ routes: [], checkpoints: null, heat: null, heatCells: [], ends: null });

  // Create the map once.
  useEffect(() => {
    const m = L.map(holder.current, { preferCanvas: true, zoomSnap: 0.5 }).setView([39.5, -98.35], 4);
    // CARTO's light basemap: free, and quiet enough for the routes and heatmap to stand out.
    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
      maxZoom: 19,
      subdomains: 'abcd',
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
    }).addTo(m);
    // The heatmap gets its own blurred pane under the routes.
    m.createPane('heat');
    m.getPane('heat').style.zIndex = 350;
    m.getPane('heat').style.filter = 'blur(10px)';
    m.getPane('heat').style.pointerEvents = 'none';
    m.createPane('routes').style.zIndex = 420;
    m.createPane('checkpoints').style.zIndex = 440;
    map.current = m;
    return () => m.remove();
  }, []);

  // A new plan: draw routes, checkpoints and heat cells from scratch.
  useEffect(() => {
    const m = map.current;
    const l = layers.current;
    l.routes.forEach((r) => r.remove());
    [l.checkpoints, l.heat, l.ends].forEach((g) => g && g.remove());
    l.routes = [];
    l.heatCells = [];
    if (!plan) return;

    l.routes = plan.routes.map((route) =>
      L.polyline(route.geometry, { pane: 'routes', color: ROUTE_COLORS[route.id], lineJoin: 'round' })
        .on('click', () => onSelect(route.id))
        .bindTooltip(route.name, { sticky: true })
        .addTo(m),
    );

    const cpRenderer = L.canvas({ pane: 'checkpoints' });
    l.checkpoints = L.layerGroup(
      plan.routes.flatMap((route) =>
        route.checkpoints.map((cp) => {
          const marker = L.circleMarker([cp.lat, cp.lon], {
            renderer: cpRenderer,
            pane: 'checkpoints',
            fillColor: LEVELS[cp.level].color,
            fillOpacity: 1,
            color: '#fff',
            weight: 1.5,
          }).bindPopup(checkpointHtml(route, cp));
          marker.routeId = route.id;
          return marker;
        }),
      ),
    ).addTo(m);

    const heatRenderer = L.canvas({ pane: 'heat', padding: 0.5 });
    const radius = plan.heatmap.grid_degrees * METERS_PER_DEGREE * 0.72;
    l.heatCells = plan.heatmap.points.map(([lat, lon]) =>
      L.circle([lat, lon], { renderer: heatRenderer, pane: 'heat', radius, stroke: false, fillOpacity: 0 }),
    );
    l.heat = L.layerGroup(l.heatCells);

    l.ends = L.layerGroup([
      L.marker([plan.origin.lat, plan.origin.lon], { title: 'Origin' }).bindTooltip(`Start: ${plan.origin.label}`),
      L.marker([plan.destination.lat, plan.destination.lon], { title: 'Destination' }).bindTooltip(
        `Finish: ${plan.destination.label}`,
      ),
    ]).addTo(m);

    m.fitBounds(L.featureGroup(l.routes).getBounds(), { padding: [40, 40] });
  }, [plan, onSelect]);

  // Selection: make the chosen route bold and bring it to the front.
  useEffect(() => {
    const l = layers.current;
    if (!plan) return;
    l.routes.forEach((line, id) => {
      const on = id === selectedId;
      line.setStyle({ weight: on ? 6 : 3.5, opacity: on ? 1 : 0.55 });
      if (on) line.bringToFront();
    });
    if (l.checkpoints) {
      l.checkpoints.eachLayer((marker) => {
        const on = marker.routeId === selectedId;
        marker.setRadius(on ? 6 : 3.5);
        marker.setStyle({ opacity: on ? 1 : 0.6, fillOpacity: on ? 1 : 0.6 });
        if (on) marker.bringToFront();
      });
    }
  }, [plan, selectedId]);

  // Heatmap: only restyle the cells whose risk level changed for this hour.
  useEffect(() => {
    const m = map.current;
    const l = layers.current;
    if (!plan || !l.heat) return;
    if (!heatVisible) {
      l.heat.remove();
      return;
    }
    if (!m.hasLayer(l.heat)) l.heat.addTo(m);
    const levels = plan.heatmap.levels;
    l.heatCells.forEach((cell, i) => {
      const level = levels[i].charCodeAt(hour) - 48;
      if (cell.shownLevel === level) return;
      cell.shownLevel = level;
      cell.setStyle({ fillColor: LEVELS[level].color, fillOpacity: level === 0 ? 0.1 : 0.5 });
    });
  }, [plan, hour, heatVisible]);

  return <div ref={holder} className="map" aria-label="Map of routes, checkpoints and weather risk" />;
}

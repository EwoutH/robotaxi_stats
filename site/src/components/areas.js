// Service-area pages for one operator, or several combined: data preparation, inputs, map, charts and table.
// Data format: see site/src/data/contract.py. Every data row carries an operator id, a key of OPERATORS below.
// Population may be missing (null) for some or all versions; residents are then left out.
import * as d3 from "npm:d3";
import * as Plot from "npm:@observablehq/plot";
import * as Inputs from "npm:@observablehq/inputs";
import {html} from "npm:htl";
import maplibregl from "npm:maplibre-gl@5.24.0";

export const slug = (name) => name.toLowerCase().replace(/\s+/g, "-");
export const fmtInt = d3.format(",.0f");
// Head count: thousands under a million (e.g. 850k), millions above (1.23M).
export const fmtPeople = (x) =>
  x < 999.5e3 ? `${d3.format(".0f")(x / 1e3)}k` : `${d3.format(".2f")(x / 1e6)}M`;
// Sum of residents; "–" if none are known yet, and "+" if some are missing (e.g. a new map before its population is computed).
export function fmtResidents(values) {
  const known = values.filter((v) => v != null);
  if (!known.length) return "–";
  return fmtPeople(d3.sum(known)) + (known.length < values.length ? "+" : "");
}
export const fmtDate = d3.utcFormat("%Y-%m-%d");
export const fmtMonth = (d) => d3.utcFormat("%b %Y")(new Date(d));
const GRAY = "#6b7280";

// Each operator's name and look. ramp: light (recent) to dark (old), for coloring areas by how long they've been served.
export const OPERATORS = {
  waymo: {
    id: "waymo", name: "Waymo", color: "#2a78d6", colorName: "blue",
    ramp: ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"]
  },
  tesla: {
    id: "tesla", name: "Tesla", color: "#d6312b", colorName: "red",
    ramp: ["#f0a29b", "#ea8c83", "#e3766c", "#dc5f55", "#d6493f", "#c93a31", "#b5322a", "#9e2a23", "#87231d", "#701c17"]
  },
  zoox: {
    id: "zoox", name: "Zoox", color: "#139a8a", colorName: "teal",
    ramp: ["#9ee0d4", "#8dd0c4", "#7dc0b4", "#6cafa4", "#5b9f94", "#4b8e84", "#3a7e74", "#296d65", "#185d55", "#084c45"]
  }
};
const opColor = (d) => OPERATORS[d.operator].color;
const opName = (d) => OPERATORS[d.operator].name;

// Area units. Source data is in square miles.
export const UNITS = {mi: {label: "sq mi", factor: 1}, km: {label: "km²", factor: 2.589988}};
export function areaUnit(key) {
  const {label, factor} = UNITS[key];
  return {key, label, factor, fmt: (mi2) => `${fmtInt(mi2 * factor)} ${label}`};
}

// The loaders' areas (GeoJSON) and stats (JSON), with what every page derives from them. operator: e.g. OPERATORS.waymo.
export function prepare(areas, stats, operator) {
  const features = areas.features;
  return {
    operator,
    operators: [operator],
    features,
    timeseries: stats.timeseries,
    events: stats.events,
    dates: [...new Set(stats.timeseries.map((d) => d.date))].sort(),
    // Metros in launch order.
    allMetros: d3.groupSort(features, (v) => d3.min(v, (f) => f.properties.valid_from), (f) => f.properties.metro),
    states: Object.fromEntries(stats.metros.map((d) => [d.metro, d.state])),
    hasPop: stats.timeseries.some((d) => d.pop != null) || features.some((f) => f.properties.pop != null)
  };
}

// Several operators' prepare()d data as one, with the same fields (operator is null). Dates are those of any operator.
export function combine(parts) {
  const features = parts.flatMap((d) => d.features);
  return {
    operator: null,
    operators: parts.map((d) => d.operator),
    features,
    timeseries: parts.flatMap((d) => d.timeseries),
    events: parts.flatMap((d) => d.events),
    dates: [...new Set(parts.flatMap((d) => d.dates))].sort(),
    allMetros: d3.groupSort(features, (v) => d3.min(v, (f) => f.properties.valid_from), (f) => f.properties.metro),
    states: Object.assign({}, ...parts.map((d) => d.states)),
    hasPop: parts.some((d) => d.hasPop)
  };
}

// The data for a list of metros.
export function select(data, metros) {
  const inSel = (m) => metros.includes(m);
  const features = data.features.filter((f) => inSel(f.properties.metro));
  return {
    features,
    current: features.filter((f) => !f.properties.valid_to),
    timeseries: data.timeseries.filter((d) => inSel(d.metro)),
    events: data.events.filter((d) => inSel(d.metro)).map((d) => ({...d, date: new Date(d.date)}))
  };
}

function el(tag, className, text, onclick) {
  const node = document.createElement(tag);
  node.className = className;
  if (text != null) node.textContent = text;
  if (onclick) node.onclick = onclick;
  return node;
}

// Metro picker grouped by state (states: {metro: state name}): click a metro to toggle it, or a state name to toggle all its metros.
// Works as an Observable input: .value is the selected metros, and it fires "input" on change.
export function metroPicker(metros, states, initial = []) {
  const root = el("div", "picker");
  // Alphabetical, with metros missing a state ("Other") last.
  const groups = d3.sort(d3.groups(metros, (m) => states[m] ?? "Other"), ([state]) => [state === "Other", state]);
  let value = metros.filter((m) => initial.includes(m));
  const set = (next) => {
    value = metros.filter((m) => next.includes(m));
    render();
    root.dispatchEvent(new Event("input", {bubbles: true}));
  };
  function render() {
    const groupNodes = groups.map(([state, members]) => {
      const all = members.every((m) => value.includes(m));
      const group = el("div", "picker-group");
      group.append(
        el("button", `picker-state${all ? " on" : ""}`, state, () =>
          set(all ? value.filter((m) => !members.includes(m)) : [...value, ...members])
        ),
        ...members.map((m) =>
          el("button", `chip${value.includes(m) ? " on" : ""}`, m, () =>
            set(value.includes(m) ? value.filter((v) => v !== m) : [...value, m])
          )
        )
      );
      return group;
    });
    const clear = value.length ? [el("button", "picker-clear", "Show all", () => set([]))] : [];
    root.replaceChildren(...groupNodes, ...clear);
  }
  Object.defineProperty(root, "value", {get: () => value, set: (v) => ((value = v), render())});
  render();
  return root;
}

// Toggle chips for operators, in each operator's color; at least one stays on. Same input contract as metroPicker.
export function operatorPicker(operators, initial = operators.map((d) => d.id)) {
  const root = el("div", "picker");
  let value = initial;
  function render() {
    root.replaceChildren(
      ...operators.map((op) => {
        const on = value.includes(op.id);
        const chip = el("button", `chip${on ? " on" : ""}`, op.name, () => {
          if (on && value.length === 1) return;
          value = operators.map((d) => d.id).filter((id) => (id === op.id ? !on : value.includes(id)));
          render();
          root.dispatchEvent(new Event("input", {bubbles: true}));
        });
        chip.style.setProperty("--accent", op.color);
        return chip;
      })
    );
  }
  Object.defineProperty(root, "value", {get: () => value, set: (v) => ((value = v), render())});
  render();
  return root;
}

// Small segmented control, e.g. for units. Same input contract as metroPicker.
export function segmented(options, initial) {
  const root = el("div", "segmented");
  let value = initial;
  const render = () =>
    root.replaceChildren(
      ...Object.entries(options).map(([key, label]) =>
        el("button", key === value ? "on" : "", label, () => {
          value = key;
          render();
          root.dispatchEvent(new Event("input", {bubbles: true}));
        })
      )
    );
  Object.defineProperty(root, "value", {get: () => value, set: (v) => ((value = v), render())});
  render();
  return root;
}

// Dates on which any of these metro versions starts or ends: the slider steps for a selection.
export const changeDates = (features) =>
  [...new Set(features.flatMap((f) => [f.properties.valid_from, f.properties.valid_to]).filter(Boolean))].sort();

// Slider over dates on a linear time axis, holding at a date (ticked) until the next one is reached, with a play button that
// steps through them and the date shown. Works as an Observable input whose value is the index into dates.
// Playback stops on invalidation.
export function timeline(dates, invalidation) {
  const DAY = 864e5;
  const days = dates.map((d) => Math.round((new Date(d) - new Date(dates[0])) / DAY));
  const ticks = html`<datalist>${days.map((d) => html`<option value=${d}>`)}</datalist>`;
  ticks.id = `timeline-ticks-${Math.random().toString(36).slice(2)}`;
  const slider = html`<input type="range" min="0" max=${days.at(-1)} step="1" list=${ticks.id}>`;
  const playButton = html`<button class="play" title="Play">▶</button>`;
  const dateLabel = html`<span class="timeline-date"></span>`;
  const node = html`<div class="timeline">${playButton}${slider}${ticks}${dateLabel}</div>`;
  let index = dates.length - 1;
  Object.defineProperty(node, "value", {get: () => index});
  const show = () => {
    slider.value = days[index];
    dateLabel.textContent = dates[index];
  };
  show();
  // Snap back to the last date at or before the thumb; only a change of date reaches the page.
  slider.addEventListener("input", (event) => {
    const reached = d3.bisectRight(days, +slider.value) - 1;
    const changed = reached !== index;
    index = reached;
    show();
    if (!changed) event.stopPropagation();
  });

  let timer = null;
  const setIndex = (i) => {
    index = i;
    show();
    node.dispatchEvent(new Event("input", {bubbles: true}));
  };
  const stop = () => {
    clearInterval(timer);
    timer = null;
    playButton.textContent = "▶";
  };
  playButton.onclick = () => {
    if (timer) return stop();
    if (index >= dates.length - 1) setIndex(0);
    playButton.textContent = "❚❚";
    timer = setInterval(() => (index >= dates.length - 1 ? stop() : setIndex(index + 1)), 150);
  };
  invalidation.then(stop);
  return node;
}

// Is this metro version in force on a date? (ISO date strings compare correctly.)
export const activeOn = (f, date) =>
  f.properties.valid_from <= date && (!f.properties.valid_to || f.properties.valid_to > date);

// A row of headline numbers, [[label, value]] (null entries are skipped), with the unit switch on the right.
export function tiles(items, unitInput) {
  const tile = ([label, value]) => html`<div><div class="stat-label">${label}</div><div class="stat-value">${value}</div></div>`;
  return html`<div class="stats">${items.filter(Boolean).map(tile)}<div class="stats-unit">${unitInput}</div></div>`;
}

// Headline numbers for one operator's selection on a date.
export function statTiles(data, sel, date, unit, unitInput) {
  const live = sel.features.filter((f) => activeOn(f, date));
  return tiles([
    ["Service area", unit.fmt(d3.sum(live, (f) => f.properties.area_mi2))],
    data.hasPop ? ["Residents inside", fmtResidents(live.map((f) => f.properties.pop))] : null,
    ["Metros", new Set(live.map((f) => f.properties.metro)).size],
    ["Expansions so far", sel.events.filter((d) => d.kind === "expansion" && fmtDate(d.date) <= date).length]
  ], unitInput);
}

// Sequential blue ramp, light (recent) to dark (old): darker = served longer.
const RAMP = ["#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"];
export const ageColor = (start, end, ramp = RAMP) =>
  d3.scaleSequential([new Date(start), new Date(end)], d3.piecewise(d3.interpolateRgb, [...ramp].reverse()));

export function ageLegend(color, dates) {
  return Plot.legend({
    color: {type: "utc", domain: [new Date(dates[0]), new Date(dates.at(-1))], interpolate: color.interpolator()},
    label: "First on the map (darker = served longer)",
    width: 300
  });
}

// Planar point-in-polygon, fine at city scale. point = [lon, lat].
function containsPoint(geometry, point) {
  const polys = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  return polys.some(([outer, ...holes]) => d3.polygonContains(outer, point) && !holes.some((h) => d3.polygonContains(h, point)));
}

// Plain-language answer to "is this spot served, and since when?", a line per operator.
export function lookup(data, point) {
  const hits = data.features.filter((f) => containsPoint(f.geometry, point));
  const lines = data.operators.flatMap(({id, name}) => {
    const mine = hits.filter((f) => f.properties.operator === id);
    if (!mine.length) return [];
    const metro = mine[0].properties.metro;
    const first = d3.min(mine, (f) => f.properties.valid_from);
    return mine.some((f) => !f.properties.valid_to)
      ? [`Inside ${name}'s <b>${metro}</b> service area, since the map of <b>${first}</b>.`]
      : [`Was inside ${name}'s <b>${metro}</b> service area from ${first} to ${d3.max(mine, (f) => f.properties.valid_to)}, but not anymore.`];
  });
  const names = new Intl.ListFormat("en", {type: "disjunction"}).format(data.operators.map((d) => d.name));
  return lines.length ? lines.join("<br>") : `Not inside any ${names} service area.`;
}

const empty = {type: "FeatureCollection", features: []};

// Vector base map (OpenFreeMap, no key needed) with GeoJSON sources "areas" and "dots"; see drawAreas.
// Clicking the map, or "my location", answers whether that spot is served.
export async function areaMap(container, dark, data) {
  const map = new maplibregl.Map({
    container,
    style: `https://tiles.openfreemap.org/styles/${dark ? "dark" : "positron"}`,
    center: [-98, 37],
    zoom: 3,
    cooperativeGestures: true,
    attributionControl: {compact: true}
  });
  map.addControl(new maplibregl.NavigationControl({showCompass: false}), "top-right");
  const geolocate = new maplibregl.GeolocateControl({fitBoundsOptions: {maxZoom: 12}});
  map.addControl(geolocate, "top-right");
  // Exposed on the map so the page can switch units.
  map.scale = new maplibregl.ScaleControl({maxWidth: 120, unit: "imperial"});
  map.addControl(map.scale, "bottom-left");
  await map.once("load");
  map.resize();
  map.addSource("areas", {type: "geojson", data: empty});
  map.addLayer({id: "areas-fill", type: "fill", source: "areas", paint: {"fill-color": ["get", "color"], "fill-opacity": 0.45}});
  map.addLayer({
    id: "areas-line",
    type: "line",
    source: "areas",
    paint: {"line-color": ["get", "color"], "line-width": ["case", ["get", "active"], 1.5, 0.75]}
  });
  // One dot per metro when zoomed out, where the areas themselves are too small to see.
  map.addSource("dots", {type: "geojson", data: empty});
  map.addLayer({
    id: "dots",
    type: "circle",
    source: "dots",
    maxzoom: 7,
    paint: {"circle-color": ["get", "color"], "circle-radius": 6, "circle-stroke-color": "#fff", "circle-stroke-width": 1.5}
  });
  map.on("click", (e) => popup(map, e.lngLat, lookup(data, [e.lngLat.lng, e.lngLat.lat])));
  geolocate.on("geolocate", ({coords: {longitude, latitude}}) =>
    popup(map, [longitude, latitude], lookup(data, [longitude, latitude]))
  );
  return map;
}

function popup(map, lngLat, html) {
  new maplibregl.Popup({closeButton: false, maxWidth: "280px"}).setLngLat(lngLat).setHTML(html).addTo(map);
}

// [[west, south], [east, north]] of a list of GeoJSON features.
export const bounds = (features) => d3.geoBounds({type: "FeatureCollection", features});

// Draw every version up to date (or with history false, only those in force), colored by fill(feature), and a dot in the
// operator's color per area in force.
export function drawAreas(map, features, date, fill, {history = true} = {}) {
  // Oldest last, so it draws on top and the rings show how each area grew.
  const shown = d3.sort(features.filter((f) => (history ? f.properties.valid_from <= date : activeOn(f, date))), (f) => f.properties.valid_from).reverse();
  map.getSource("areas").setData({
    type: "FeatureCollection",
    features: shown.map((f) => ({...f, properties: {...f.properties, color: fill(f), active: activeOn(f, date)}}))
  });
  map.getSource("dots").setData({
    type: "FeatureCollection",
    features: shown
      .filter((f) => activeOn(f, date))
      .map((f) => ({type: "Feature", geometry: {type: "Point", coordinates: d3.geoCentroid(f)}, properties: {color: opColor(f.properties)}}))
  });
}

// Area and residents over time, a line per operator: the total, or with metros picked, one row per metro.
// once: [{date, metro, area_mi2}], the area of all operators with overlaps counted once, drawn dashed in gray ("All
// metros" as metro for the total). gaps: [{operator, from, to}], stretches without a source, where a line is faded.
export function growthCharts(data, timeseries, {picked, width, unit, once = [], gaps = []}) {
  const multi = data.operators.length > 1;
  let rows = picked.length
    ? timeseries
    : d3.rollups(timeseries, (v) => ({area_mi2: d3.sum(v, (d) => d.area_mi2), pop: d3.sum(v, (d) => d.pop)}), (d) => d.operator, (d) => d.date)
        .flatMap(([operator, byDate]) => byDate.map(([date, t]) => ({operator, date, metro: "All metros", ...t})));
  // Operators' snapshots end on different dates: carry each line to the last date while its areas are in force.
  if (multi) rows = rows.concat(carryToEnd(data, rows));
  rows = d3.sort(rows, (d) => d.date).map((d) => ({
    ...d,
    date: new Date(d.date),
    name: opName(d),
    carried: gaps.some((g) => g.operator === d.operator && d.date > g.from && d.date < g.to)
  }));
  const ONCE = "All, overlaps counted once";
  const onceRows = once.map((d) => ({...d, date: new Date(d.date), name: ONCE}));
  const xDomain = [new Date(data.dates[0]), new Date(data.dates.at(-1))];
  const color = {
    domain: [...data.operators.map((d) => d.name), ...(once.length ? [ONCE] : [])],
    range: [...data.operators.map((d) => d.color), GRAY]
  };
  const c = multi ? "name" : data.operator.color;

  function growth(y, title, format, withOnce = false) {
    const opts = {x: "date", y, fy: "metro", z: "name", curve: "step-after"};
    const all = withOnce ? rows.concat(onceRows) : rows;
    return Plot.plot({
      title,
      width: Math.min(width, 640),
      height: picked.length > 1 ? 30 + 110 * picked.length : 260,
      marginRight: picked.length ? 100 : 20,
      x: {domain: xDomain, label: null},
      y: {grid: true, label: null, ticks: 4, domain: [0, d3.max(all, y) || 1], nice: true},
      fy: {label: null, axis: picked.length ? "right" : null},
      color: {...color, legend: multi && withOnce},
      marks: [
        multi ? null : Plot.areaY(rows, {...opts, fill: c, fillOpacity: 0.15}),
        withOnce ? Plot.lineY(onceRows, {...opts, stroke: "name", strokeWidth: 1.5, strokeDasharray: "4,3"}) : null,
        // Faded under the gaps, solid elsewhere.
        Plot.lineY(rows, {...opts, stroke: c, strokeWidth: 2, strokeOpacity: 0.3}),
        Plot.lineY(rows, {...opts, y: (d) => (d.carried ? NaN : y(d)), stroke: c, strokeWidth: 2}),
        Plot.ruleY([0]),
        // Mark the latest value, so a metro with a single snapshot still shows up.
        Plot.dot(rows, Plot.selectLast({x: "date", y, fy: "metro", z: "name", fill: c, r: 3})),
        Plot.tip(all, Plot.pointerX({x: "date", y, fy: "metro", title: (d) => `${multi ? `${d.name}\n` : ""}${d.metro}\n${fmtDate(d.date)}\n${format(d)}`}))
      ]
    });
  }

  const area = html`<div class="card">${growth((d) => d.area_mi2 * unit.factor, `Service area (${unit.label})`, (d) => unit.fmt(d.area_mi2), true)}</div>`;
  if (!data.hasPop) return area;
  const pop = html`<div class="card">${growth((d) => (d.pop == null ? null : d.pop / 1e6), "Residents inside (millions)", (d) => `${fmtInt(d.pop)} residents`)}</div>`;
  return html`<div class="grid grid-cols-2">${area}${pop}</div>`;
}

// For each operator and metro (or "All metros"), its last row again on the last date of data, if its areas are still in force.
function carryToEnd(data, rows) {
  const end = data.dates.at(-1);
  return d3.groups(rows, (d) => d.operator, (d) => d.metro).flatMap(([operator, byMetro]) =>
    byMetro.flatMap(([metro, v]) => {
      const last = d3.greatest(v, (d) => d.date);
      const inForce = data.features.some(
        ({properties: p}) => p.operator === operator && !p.valid_to && (metro === "All metros" || p.metro === metro)
      );
      return last.date < end && inForce ? [{...last, date: end}] : [];
    })
  );
}

// One row per metro, a dot per event sized by the area added. milestones marks other dated events per metro (e.g. a new
// vehicle) with a triangle: {label (in the title), items: [{date: "YYYY-MM-DD", metro, title}]}.
export function eventsChart(data, events, {metros, width, unit, milestones = null}) {
  const multi = data.operators.length > 1;
  const marked = milestones ? milestones.items.filter((d) => metros.includes(d.metro)) : [];
  const kinds = multi ? "launches (filled), expansions (open)" : `launches (${data.operator.colorName}), expansions (open)`;
  // With several operators, each gets its own lane within a metro's row.
  const lane = (i) => (multi ? (i - (data.operators.length - 1) / 2) * 9 : 0);
  return Plot.plot({
    title: `Earliest data (gray), ${kinds}${milestones ? `, ${milestones.label} (▼)` : ""}`,
    width,
    height: 40 + metros.length * (multi ? 36 : 28),
    marginLeft: 100,
    x: {domain: [new Date(data.dates[0]), new Date(d3.max([data.dates.at(-1), ...marked.map((d) => d.date)]))], grid: true, label: null, insetLeft: 16, insetRight: 16},
    y: {domain: metros, label: null},
    r: {domain: [0, d3.max(data.events, (d) => d.added)], range: [0, 14]},
    marks: [
      ...data.operators.map(({id, name, color}, i) =>
        Plot.dot(events.filter((d) => d.operator === id), {
          x: "date",
          y: "metro",
          r: "added",
          dy: lane(i),
          fill: (d) => (d.kind === "earliest_data" ? GRAY : d.kind === "launch" ? color : "none"),
          stroke: (d) => (d.kind === "earliest_data" ? GRAY : color),
          strokeWidth: 2,
          channels: {
            ...(multi ? {Operator: () => name} : {}),
            Kind: "kind_label",
            Added: (d) => unit.fmt(d.added),
            ...(data.hasPop ? {"Residents added": (d) => (d.pop_added == null ? "–" : fmtInt(d.pop_added))} : {})
          },
          tip: {format: {x: fmtDate, y: true, r: false, fill: false, stroke: false}}
        })
      ),
      Plot.dot(marked, {
        x: (d) => new Date(d.date),
        y: "metro",
        symbol: "triangle",
        rotate: 180,
        r: 4.5,
        dy: -11,
        fill: "currentColor",
        title: (d) => `${d.metro}\n${d.date}\n${d.title}`,
        tip: true
      })
    ]
  });
}

// Every event, newest first. columns adds page-specific columns, {label: (event) => value}, with their format.
export function eventsTable(data, events, unit, {columns = {}, format = {}} = {}) {
  const added = `Added (${unit.label})`;
  const after = `Area after (${unit.label})`;
  return Inputs.table(
    d3.sort(events, (d) => d.date).reverse().map((d) => ({
      Date: d.date,
      ...(data.operators.length > 1 ? {Operator: opName(d)} : {}),
      Metro: d.metro,
      Kind: d.kind_label,
      [added]: d.added * unit.factor,
      [after]: d.after * unit.factor,
      ...(data.hasPop ? {"Residents added": d.pop_added} : {}),
      ...Object.fromEntries(Object.entries(columns).map(([label, get]) => [label, get(d)]))
    })),
    {
      format: {
        Date: fmtDate,
        [added]: fmtInt,
        [after]: fmtInt,
        "Residents added": (x) => (x == null ? "–" : fmtInt(x)),
        ...format
      }
    }
  );
}

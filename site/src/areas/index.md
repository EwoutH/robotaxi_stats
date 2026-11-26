---
title: Robotaxi service areas
toc: false
---

<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.0/dist/maplibre-gl.css">
<style>:root { --accent: #52525b; }</style>

```js
import {OPERATORS, slug, fmtMonth, areaUnit, prepare, combine, select, operatorPicker, metroPicker, segmented, timeline, changeDates, activeOn, tiles, areaMap, bounds, drawAreas, growthCharts, eventsChart, eventsTable} from "../components/areas.js";

const parts = [
  prepare(await FileAttachment("../data/waymo_areas.geojson").json(), await FileAttachment("../data/waymo_stats.json").json(), OPERATORS.waymo),
  prepare(await FileAttachment("../data/tesla_areas.geojson").json(), await FileAttachment("../data/tesla_stats.json").json(), OPERATORS.tesla),
  prepare(await FileAttachment("../data/zoox_areas.geojson").json(), await FileAttachment("../data/zoox_stats.json").json(), OPERATORS.zoox)
];
const overlap = FileAttachment("../data/areas_overlap.json").json();
```

```js
const full = combine(parts);
const fromHash = location.hash.slice(1).split(",");
const list = (xs) => new Intl.ListFormat("en").format(xs);
// The same for nodes (e.g. links): the list's words around them.
const listNodes = (nodes) => {
  let i = 0;
  return new Intl.ListFormat("en").formatToParts(nodes.map(() => "x")).map((p) => (p.type === "element" ? nodes[i++] : p.value));
};
// Stretches without a boundary source: from the last announced boundary (AV Map) to the first one a tracker recorded.
const gaps = parts.flatMap(({operator, features}) => {
  const p = features.map((f) => f.properties);
  const from = d3.max(p.filter((d) => d.source === "av_map"), (d) => d.valid_from);
  const to = d3.min(p.filter((d) => d.date_kind === "first_seen"), (d) => d.valid_from);
  return from && to > from ? [{operator: operator.id, name: operator.name, from, to}] : [];
});
const swatch = (op) => html`<span style="color: ${op.color}">●</span> ${op.name}`;
```

<div class="eyebrow"><a href="../">Robotaxi stats</a></div>

# Robotaxi service areas

<p class="lede">Where ${list(full.operators.map((d) => d.name))}'s robotaxis can take you, ${fmtMonth(full.dates[0])} to ${fmtMonth(full.dates.at(-1))}, on one map. Each operator also has its own page: ${listNodes(full.operators.map((d) => html`<a href="./${d.id}">${d.name}</a>`))}.</p>

<p class="small muted">The operators' data are not equally good: Waymo publishes its maps, while Tesla's and Zoox's boundaries are traced by community projects, often dated weeks late, with months missing. Compare growth with care; see <a href="#how-the-sources-differ">how the sources differ</a>.</p>

```js
const ops = view(operatorPicker(full.operators));
```

```js
const picked = view(metroPicker(full.allMetros, full.states, full.allMetros.filter((m) => fromHash.includes(slug(m)))));
```

```js
const unitInput = segmented({mi: "mi²", km: "km²"}, "mi");
const unitKey = Generators.input(unitInput);
```

```js
const unit = areaUnit(unitKey);
```

```js
// The operators switched on, as one dataset. Nothing picked = all metros; the metros are kept in the URL.
const data = combine(parts.filter((d) => ops.includes(d.operator.id)));
const key = [...ops].sort().join(",");
const metros = picked.length ? picked : data.allMetros;
const sel = select(data, metros);
history.replaceState(null, "", picked.length ? `#${picked.map(slug).join(",")}` : location.pathname);

// Area served by the operators switched on, overlaps counted once, and area served by two or more, on a date.
function overlapOn(date, ms) {
  const rows = overlap.rows.filter((r) => r.operators === key && ms.includes(r.metro) && r.date <= date);
  const latest = d3.rollups(rows, (v) => d3.greatest(v, (r) => r.date), (r) => r.metro).map(([, r]) => r);
  return {union: d3.sum(latest, (r) => r.union_mi2), shared: d3.sum(latest, (r) => r.shared_mi2), byMetro: new Map(latest.map((r) => [r.metro, r]))};
}
```

```js
// With metros picked, the slider steps only through their boundary changes.
const changes = changeDates(sel.features);
const steps = picked.length && changes.length ? changes : data.dates;
const pick = view(timeline(steps, invalidation));
```

```js
const date = steps[pick];
const live = sel.features.filter((f) => activeOn(f, date));
const now = overlapOn(date, metros);
// Metro -> operators in force there.
const servedBy = d3.rollup(live, (v) => new Set(v.map((f) => f.properties.operator)), (f) => f.properties.metro);
```

```js
tiles([
  ["Service area, overlaps counted once", unit.fmt(now.union)],
  ["Served by two or more", unit.fmt(now.shared)],
  ...data.operators.map((op) => [swatch(op), unit.fmt(d3.sum(live.filter((f) => f.properties.operator === op.id), (f) => f.properties.area_mi2))]),
  ["Metros", servedBy.size],
  ["With two or more operators", [...servedBy.values()].filter((s) => s.size > 1).length]
], unitInput)
```

```js
const mapDiv = display(html`<div class="map"></div>`);
// The map answers for every operator, also those switched off.
const map = await areaMap(mapDiv, dark, full);
invalidation.then(() => map.remove());
```

```js
map.scale.setUnit(unit.key === "km" ? "metric" : "imperial");
```

```js
if (sel.current.length) map.fitBounds(bounds(sel.current), {padding: 40, maxZoom: 11});
```

```js
drawAreas(map, sel.features, date, (f) => OPERATORS[f.properties.operator].color, {history: false});
```

<div class="map-footer">

```js
Plot.legend({color: {domain: data.operators.map((d) => d.name), range: data.operators.map((d) => d.color)}})
```

<span class="hint">Areas in force on the date; where they overlap, colors mix. Click the map to see who serves a spot.</span>

</div>

## Growth

```js
// The area of all operators switched on, overlaps counted once: per metro picked, or the total.
const end = data.dates.at(-1);
const onceDates = [...new Set(overlap.rows.filter((r) => r.operators === key).map((r) => r.date))]
  .filter((d) => d >= data.dates[0] && d < end).concat([end]).sort();
const series = (metro, ms) => {
  const rows = onceDates.map((d) => ({date: d, metro, area_mi2: overlapOn(d, ms).union}));
  return rows.slice(Math.max(0, rows.findIndex((r) => r.area_mi2 > 0))); // from the first service on
};
const once = picked.length ? picked.flatMap((metro) => series(metro, [metro])) : series("All metros", data.allMetros);
```

```js
growthCharts(data, sel.timeseries, {picked, width, unit, once, gaps: gaps.filter((g) => ops.includes(g.operator))})
```

<p class="small muted">A line per operator; the dashed gray line counts every square mile once, also where operators overlap. Faded stretches have no boundary source (${list(gaps.map((g) => `${g.name} ${g.from} to ${g.to}`))}): the last known boundary is assumed to stay in force. Residents are not added up across operators, as those in overlapping areas would be counted twice.</p>

<div class="card">

```js
eventsChart(data, sel.events, {metros, width, unit})
```

</div>

## Metros with more than one operator

```js
const sharedRows = d3.sort([...servedBy].filter(([, s]) => s.size > 1), ([metro]) => -now.byMetro.get(metro)?.shared_mi2).map(([metro, s]) => {
  const areaOf = (id) => d3.sum(live.filter((f) => f.properties.metro === metro && f.properties.operator === id), (f) => f.properties.area_mi2);
  const shared = now.byMetro.get(metro)?.shared_mi2 ?? 0;
  return {
    Metro: metro,
    ...Object.fromEntries(data.operators.map((op) => [op.name, s.has(op.id) ? areaOf(op.id) * unit.factor : null])),
    [`Shared (${unit.label})`]: shared * unit.factor,
    "Of smallest area": shared / d3.min([...s], areaOf)
  };
});
const dash = (x) => (x == null ? "–" : d3.format(",.0f")(x));
display(sharedRows.length
  ? Inputs.table(sharedRows, {
      format: {
        ...Object.fromEntries(data.operators.map((op) => [op.name, dash])),
        [`Shared (${unit.label})`]: dash,
        "Of smallest area": d3.format(".0%")
      }
    })
  : html`<p class="muted">None of the metros shown has two or more of these operators on ${date}.</p>`);
```

<p class="small muted">Areas in ${unit.label} on ${date}. "Shared" is the area served by two or more of them; "of smallest area" is how much of the smallest operator's area that is (100% means its whole area is also served by another). Pick a metro above to compare its growth per operator.</p>

## Earliest data, launches and expansions

```js
eventsTable(data, sel.events, unit)
```

## How the sources differ

```js
const latest = Object.fromEntries(parts.map((d) => [d.operator.id, d.dates.at(-1)]));
```

- **Waymo** publishes maps of its service areas. They are traced from those maps, checked daily, and dated by the first verified map; the latest data is from ${latest.waymo}. Boundaries are accurate to about 50–300 m.
- **Tesla** and **Zoox** publish only map images. Their boundaries come from two community projects, [AV Map](https://github.com/path-avmap/av-map-data) (dated by announcements) and [Robotaxi Tracker](https://github.com/Robotaxi-Tracker/robotaxi-service-areas) (dated when it first recorded a shape, which can be weeks after the change), and for Tesla also from its announcement maps, traced here. Neither project has boundaries for ${list(gaps.map((g) => `${g.name} from ${g.from} to ${g.to}`))}. The latest change in the data is from ${latest.tesla} for Tesla and ${latest.zoox} for Zoox; later changes, such as Zoox's expansion to downtown Las Vegas, are missing.
- **A service area is not the same service.** It says where rides can go, not how many cars there are, how long the wait is or who may ride: Zoox's San Francisco area is for select riders only, and Tesla's areas are included only for cities tesla.com lists as open.
- **Overlap** is computed per metro in an equal-area projection. As boundaries are only accurate to a few hundred meters, overlaps narrower than about 300 m (two areas following the same road, say) are left out. Residents of the overlapping areas are not computed.
- **Residents** are from the 2020 Census, counted the same way for every operator. Population growth since 2020 is not included.

<p class="small muted">Details per operator: <a href="https://github.com/EwoutH/robotaxi_stats/tree/main/areas/waymo">Waymo</a>, <a href="https://github.com/EwoutH/robotaxi_stats/tree/main/areas/tesla">Tesla</a>, <a href="https://github.com/EwoutH/robotaxi_stats/tree/main/areas/zoox">Zoox</a>; overlap: <a href="https://github.com/EwoutH/robotaxi_stats/blob/main/site/src/data/areas_overlap.json.py">method</a>.</p>

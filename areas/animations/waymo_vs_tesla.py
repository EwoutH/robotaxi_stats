"""Animated maps of Waymo and Tesla service areas over time, one GIF per state.

Reads the Waymo dataset (areas/waymo/waymo_service_areas.gpkg, layer metro_versions)
and the Tesla one (areas/tesla/tesla_service_areas.geojson). Background: 2020 Census
Urban Areas and shoreline-clipped counties, downloaded into areas/raw/census/.

    python areas/animations/waymo_vs_tesla.py            # all states
    python areas/animations/waymo_vs_tesla.py Florida    # one state

Writes out/<state>.gif next to this script.
"""
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import shapely
from PIL import Image

HERE = Path(__file__).resolve().parent
AREAS = HERE.parent
CENSUS = AREAS / "raw" / "census"
OUT = HERE / "out"

WAYMO = "#2a78d6"  # OPERATORS in site/src/components/areas.js
TESLA = "#d6312b"
WATER = "#dfe6ec"
LAND = "#f7f7f5"
URBAN = "#e6e4df"

# Panels per state: title -> (Waymo metros, Tesla cities). Equal-area CRS per state.
STATES = {
    "Texas": {
        "crs": 3083,
        "start": "2025-06-01",
        "panels": {
            "Austin": (["Austin"], ["Austin"]),
            "Dallas–Fort Worth": (["Dallas", "Fort Worth"], ["Dallas", "Fort Worth"]),
            "Houston": (["Houston"], ["Houston"]),
            "San Antonio": (["San Antonio"], ["San Antonio"]),
        },
        "grid": (2, 2),
    },
    "Florida": {
        "crs": 3086,
        "start": "2026-01-01",
        "panels": {
            "Tampa": (["Tampa"], ["Tampa"]),
            "Orlando": (["Orlando"], ["Orlando"]),
            "Miami": (["Miami"], ["Miami"]),
        },
        "grid": (1, 3),
    },
}

COUNTIES_URL = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_county_500k.zip"
MI2 = 2.589988e6  # m² per sq mi


def load_versions():
    w = gpd.read_file(AREAS / "waymo" / "waymo_service_areas.gpkg", layer="metro_versions")
    w = w.rename(columns={"metro": "place"})[["place", "valid_from", "valid_to", "geometry"]]
    w["operator"] = "waymo"
    t = gpd.read_file(AREAS / "tesla" / "tesla_service_areas.geojson")
    t = t.rename(columns={"city": "place"})[["place", "valid_from", "valid_to", "geometry"]]
    t["operator"] = "tesla"
    v = pd.concat([w, t], ignore_index=True)
    for c in ("valid_from", "valid_to"):
        v[c] = pd.to_datetime(v[c]).dt.tz_localize(None).dt.normalize()
    return gpd.GeoDataFrame(v, geometry="geometry", crs=4326)


def background(state_fips, crs, bbox):
    zip_path = CENSUS / "cb_2023_us_county_500k.zip"
    if not zip_path.exists():
        CENSUS.mkdir(parents=True, exist_ok=True)
        zip_path.write_bytes(requests.get(COUNTIES_URL, timeout=120).content)
    counties = gpd.read_file(zip_path, bbox=bbox)
    counties = counties[counties.STATEFP == state_fips].to_crs(crs)
    urban = gpd.read_file(CENSUS / "tl_2023_us_uac20.zip", bbox=bbox).to_crs(crs)
    # Urban Areas aren't clipped to the shore; keep only their land part.
    urban = gpd.clip(urban, counties.union_all())
    return counties, urban


def active(v, date):
    return v[(v.valid_from <= date) & (v.valid_to.isna() | (v.valid_to > date))]


def main(only=None):
    OUT.mkdir(exist_ok=True)
    versions = load_versions()
    fips = pd.read_csv(AREAS / "metros.csv", dtype=str).set_index("state").state_fips.to_dict()
    today = pd.Timestamp.today().normalize()

    for state, cfg in STATES.items():
        if only and state != only:
            continue
        crs = cfg["crs"]
        panels = cfg["panels"]
        # Versions per panel, projected; the area is computed once per version.
        pv = {}
        for title, (wm, tc) in panels.items():
            sel = versions[
                ((versions.operator == "waymo") & versions.place.isin(wm))
                | ((versions.operator == "tesla") & versions.place.isin(tc))
            ].to_crs(crs)
            sel["mi2"] = sel.area / MI2
            pv[title] = sel
        allv = pd.concat(pv.values())
        bbox = tuple(gpd.GeoSeries(allv.geometry, crs=crs).to_crs(4326).total_bounds)
        pad = 0.3
        counties, urban = background(fips[state], crs, (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad))

        # Frames: weekly from the start, plus every change date and today.
        start = pd.Timestamp(cfg["start"])
        changes = sorted({d for d in allv.valid_from if d >= start} | {d for d in allv.valid_to.dropna() if d >= start})
        dates = sorted(set(pd.date_range(start, today, freq="7D")) | set(c for c in changes if c <= today) | {today})

        # State totals per operator on every frame date.
        totals = {op: [] for op in ("waymo", "tesla")}
        for d in dates:
            on = active(allv, d)
            for op in totals:
                totals[op].append(on[on.operator == op].mi2.sum())

        frames = render(state, cfg, pv, counties, urban, dates, totals)
        hold = 12  # extra copies of the last frame
        durations = [140] * (len(frames) - 1) + [140 * hold]
        out = OUT / f"{state.lower()}.gif"
        frames[0].save(out, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
        print(f"{out}: {len(frames)} frames, {out.stat().st_size / 1e6:.1f} MB")


def panel_limits(sel, aspect):
    x0, y0, x1, y1 = sel.total_bounds
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = (x1 - x0) * 1.08, (y1 - y0) * 1.08
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    return (cx - w / 2, cx + w / 2), (cy - h / 2, cy + h / 2)


def scalebar(ax, miles):
    (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
    length = miles * 1609.344
    x, y = x0 + (x1 - x0) * 0.04, y0 + (y1 - y0) * 0.04
    ax.plot([x, x + length], [y, y], color="#555", lw=2, solid_capstyle="butt", zorder=10)
    ax.text(x + length / 2, y + (y1 - y0) * 0.015, f"{miles} mi", ha="center", va="bottom", fontsize=8, color="#555", zorder=10)


def render(state, cfg, pv, counties, urban, dates, totals):
    rows, cols = cfg["grid"]
    titles = list(pv)
    pw, ph = (6.0, 5.0) if cols == 2 else (4.6, 5.4)
    H = ph * rows + 2.6
    fig = plt.figure(figsize=(pw * cols, H), dpi=90, facecolor="white")
    gs = fig.add_gridspec(rows + 1, cols, height_ratios=[ph] * rows + [2.0], hspace=0.14, wspace=0.04,
                          left=0.06, right=0.97, top=1 - 1.05 / H, bottom=0.55 / H)
    arts = {}
    axes = [fig.add_subplot(gs[i // cols, i % cols]) for i in range(len(titles))]
    chart = fig.add_subplot(gs[rows, :])

    for ax, title in zip(axes, titles):
        ax.set_facecolor(WATER)
        counties.plot(ax=ax, color=LAND, edgecolor="#d0d0cc", linewidth=0.4, zorder=1)
        urban.plot(ax=ax, color=URBAN, linewidth=0, zorder=2)
        xl, yl = panel_limits(pv[title], pw / (ph - 0.5))
        ax.set_xlim(xl)
        ax.set_ylim(yl)
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_color("#ccc")
        span_mi = (xl[1] - xl[0]) / 1609.344
        scalebar(ax, 5 if span_mi < 45 else 10)
        ax.set_title(title, loc="left", fontsize=13, fontweight="bold", color="#222")
        # One fill and one outline per version, drawn once and shown when in force.
        for (op, color, z) in (("waymo", WAYMO, 4), ("tesla", TESLA, 5)):
            for idx, row in pv[title][pv[title].operator == op].iterrows():
                arts[(title, idx)] = draw(ax, gpd.GeoDataFrame([row], crs=pv[title].crs), color, z)
        ax.set_xlabel("")
        ax.set_ylabel("")

    x = np.array(dates, dtype="datetime64[ns]")
    chart.plot(x, totals["waymo"], color=WAYMO, lw=1, alpha=0.25)
    chart.plot(x, totals["tesla"], color=TESLA, lw=1, alpha=0.25)
    (lw_,) = chart.plot([], [], color=WAYMO, lw=2.5)
    (lt_,) = chart.plot([], [], color=TESLA, lw=2.5)
    cursor = chart.axvline(x[0], color="#999", lw=0.8)
    chart.set_xlim(x[0], x[-1])
    chart.set_ylim(0, max(max(totals["waymo"]), max(totals["tesla"])) * 1.15)
    chart.set_ylabel(f"sq mi in {state}", fontsize=9, color="#555")
    chart.spines[["top", "right"]].set_visible(False)
    chart.tick_params(labelsize=8, colors="#555")
    chart.grid(axis="y", color="#eee")

    fig.text(0.03, 1 - 0.3 / H, f"Waymo vs Tesla robotaxi service areas in {state}", fontsize=17, fontweight="bold", color="#222", va="top")
    date_txt = fig.text(0.97, 1 - 0.3 / H, "", fontsize=17, color="#222", va="top", ha="right")
    fig.text(0.97, 0.12 / H, "Data: Waymo help pages (traced), Robotaxi Tracker, AV Map, Tesla maps (traced) · github.com/EwoutH/robotaxi_stats",
             fontsize=7.5, color="#888", ha="right")

    frames = []
    dynamic = []
    for i, d in enumerate(dates):
        for a in dynamic:
            a.remove()
        dynamic = []
        for ax, title in zip(axes, titles):
            on = active(pv[title], d)
            for idx in pv[title].index:
                for a in arts[(title, idx)]:
                    a.set_visible(idx in on.index)
            vals = {op: on[on.operator == op].mi2.sum() for op in ("waymo", "tesla")}
            dynamic += label(ax, vals)
        lw_.set_data(x[: i + 1], totals["waymo"][: i + 1])
        lt_.set_data(x[: i + 1], totals["tesla"][: i + 1])
        cursor.set_xdata([x[i], x[i]])
        date_txt.set_text(d.strftime("%-d %b %Y"))
        dynamic += colored_line(fig, 0.03, 1 - 0.62 / H, [
            ("Waymo ", WAYMO, "bold"), (f"{totals['waymo'][i]:,.0f} sq mi", WAYMO, "normal"),
            ("     Tesla ", TESLA, "bold"), (f"{totals['tesla'][i]:,.0f} sq mi", TESLA, "normal"),
        ])
        fig.canvas.draw()
        img = Image.fromarray(np.asarray(fig.canvas.buffer_rgba())[..., :3])
        frames.append(img.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    plt.close(fig)
    return frames


def draw(ax, gdf, color, z):
    """Draw polygons as a fill plus an outline; return the artists so they can be removed."""
    before = len(ax.collections)
    gdf.plot(ax=ax, color=color, alpha=0.35, linewidth=0, zorder=z)
    # Outer edges only: small holes are mostly highway shields the tracing left open.
    gdf.geometry.map(lambda g: shapely.MultiLineString([p.exterior for p in getattr(g, "geoms", [g])])).plot(
        ax=ax, color=color, linewidth=1.6, zorder=z + 2)
    arts = ax.collections[before:]
    for a in arts:
        a.set_visible(False)
    return arts



def label(ax, vals):
    out = []
    y = 0.965
    for op, color, name in (("waymo", WAYMO, "Waymo"), ("tesla", TESLA, "Tesla")):
        txt = f"{name}  {vals[op]:,.0f} sq mi" if vals[op] else f"{name}  –"
        out.append(ax.text(0.03, y, txt, transform=ax.transAxes, fontsize=10.5, fontweight="bold", color=color,
                           va="top", zorder=20, bbox=dict(facecolor="white", alpha=0.8, edgecolor="none", pad=1.5)))
        y -= 0.065
    return out


def colored_line(fig, x, y, parts):
    """Text in several colours on one line."""
    out = []
    renderer = fig.canvas.get_renderer()
    for s, color, weight in parts:
        t = fig.text(x, y, s, fontsize=12, color=color, fontweight=weight, va="top")
        out.append(t)
        bb = t.get_window_extent(renderer=renderer)
        x += bb.width / fig.bbox.width
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)

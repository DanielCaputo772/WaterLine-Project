"""
WaterLine Jakarta — Flood Resilience Dashboard
Proof-of-concept city deployment for the WaterLine global platform.
Data: Open-Meteo (weather) · OpenStreetMap (streets)
"""
from __future__ import annotations

from datetime import datetime, timezone

import folium
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="WaterLine Jakarta",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.main > div:first-child { padding-top: 0.5rem; }
.block-container { padding-top: 1rem; padding-bottom: 1rem; }
footer { visibility: hidden; height: 0; }
[data-testid="metric-container"] {
    border-left: 3px solid #0ea5e9;
    background: rgba(14,165,233,0.07);
    border-radius: 0 8px 8px 0;
    padding: 0.75rem 1rem;
}
h1 { border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; margin-bottom: 1rem; }
[data-testid="stSidebar"] { border-right: 1px solid #e2e8f0; }
[data-testid="stExpander"] { border-radius: 8px; border: 1px solid #e2e8f0; }
.stButton > button:hover { border-color: #0ea5e9; color: #0ea5e9; }
</style>
""", unsafe_allow_html=True)

# ── Constants ──────────────────────────────────────────────────────────────────
JAKARTA_LAT, JAKARTA_LON = -6.2088, 106.8456
_HEADERS = {"User-Agent": "WaterLineJakarta/1.0 (tulane.edu competition)"}

NEIGHBORHOODS: dict[str, dict] = {
    "Penjaringan":    {"lat": -6.1214, "lon": 106.8107, "zone": "North Coast",         "risk_base": 95, "subsidence_cm_yr": 25},
    "Pluit":          {"lat": -6.1254, "lon": 106.7934, "zone": "North Coast",         "risk_base": 92, "subsidence_cm_yr": 22},
    "Muara Baru":     {"lat": -6.1125, "lon": 106.8009, "zone": "North Coast",         "risk_base": 90, "subsidence_cm_yr": 20},
    "Kemayoran":      {"lat": -6.1625, "lon": 106.8502, "zone": "Central Low",         "risk_base": 80, "subsidence_cm_yr": 15},
    "Cengkareng":     {"lat": -6.1440, "lon": 106.7360, "zone": "West Lowlands",       "risk_base": 82, "subsidence_cm_yr": 18},
    "Grogol":         {"lat": -6.1672, "lon": 106.7932, "zone": "West Canal Belt",     "risk_base": 75, "subsidence_cm_yr": 12},
    "Jatinegara":     {"lat": -6.2150, "lon": 106.8700, "zone": "East River Corridor", "risk_base": 78, "subsidence_cm_yr": 10},
    "Kampung Melayu": {"lat": -6.2242, "lon": 106.8651, "zone": "East River Corridor", "risk_base": 80, "subsidence_cm_yr": 12},
    "Tebet":          {"lat": -6.2262, "lon": 106.8503, "zone": "South Central",       "risk_base": 60, "subsidence_cm_yr": 8},
    "Kebayoran Baru": {"lat": -6.2435, "lon": 106.7982, "zone": "South Elevated",      "risk_base": 45, "subsidence_cm_yr": 5},
}

# Badan Penanggulangan Bencana Daerah (BPBD) — demo drainage infrastructure
BPBD_STATIONS: list[dict] = [
    {"id": "JK-01", "name": "Pluit Reservoir Pump",        "lat": -6.1270, "lon": 106.7950, "capacity_pct": 55,  "status": "DEGRADED"},
    {"id": "JK-02", "name": "Ciliwung River Gate",         "lat": -6.1800, "lon": 106.8300, "capacity_pct": 70,  "status": "OPERATIONAL"},
    {"id": "JK-03", "name": "Cengkareng Drain Pump",       "lat": -6.1500, "lon": 106.7400, "capacity_pct": 82,  "status": "OPERATIONAL"},
    {"id": "JK-04", "name": "Penjaringan Outfall Gate",    "lat": -6.1200, "lon": 106.8100, "capacity_pct": 40,  "status": "DEGRADED"},
    {"id": "JK-05", "name": "East Flood Canal Control",    "lat": -6.1950, "lon": 106.8800, "capacity_pct": 88,  "status": "OPERATIONAL"},
    {"id": "JK-06", "name": "West Flood Canal Pump",       "lat": -6.1600, "lon": 106.7800, "capacity_pct": 65,  "status": "OPERATIONAL"},
]

NEIGHBORHOOD_STATION: dict[str, str] = {
    "Penjaringan": "JK-04", "Pluit": "JK-01",       "Muara Baru": "JK-04",
    "Kemayoran":   "JK-02", "Cengkareng": "JK-03",  "Grogol": "JK-06",
    "Jatinegara":  "JK-05", "Kampung Melayu": "JK-02", "Tebet": "JK-02",
    "Kebayoran Baru": "JK-06",
}

HISTORIC_EVENTS = [
    {"date": "Feb 2002",       "rain_mm": 340,  "note": "340 mm in 3 days. 60% of Jakarta submerged. 30 deaths, 400,000 displaced. Ciliwung River catastrophically overtopped."},
    {"date": "Feb 2007",       "rain_mm": 440,  "note": "Worst floods in living memory. 70% of the city underwater. $900M damage. 80 deaths, 590,000 displaced."},
    {"date": "Jan 2013",       "rain_mm": 280,  "note": "Presidential Palace flooded for first time in history. Kampung Melayu and Jatinegara severely inundated."},
    {"date": "Jan 2020",       "rain_mm": 377,  "note": "377 mm on New Year's Day — highest single-day rainfall in 150 years. 60 deaths, 400,000 displaced. Toll roads submerged."},
]

PRESETS: dict[str, dict] = {
    "routine": {
        "label": "🌧️ Routine Wet Season Rain",
        "color": "#10b981",
        "rainfall_mm_hr": 22, "duration_hr": 3,
        "ciliwung_m": 5.5, "sea_surge_m": 0.2, "drainage_pct": 80,
        "description": "22 mm/hr wet season rain. Ciliwung within normal range. BPBD pumping stations operational.",
    },
    "floods2013": {
        "label": "⛈️ January 2013 Floods",
        "color": "#f59e0b",
        "rainfall_mm_hr": 38, "duration_hr": 8,
        "ciliwung_m": 8.5, "sea_surge_m": 0.6, "drainage_pct": 50,
        "description": "280 mm in 3 days. Presidential Palace flooded for first time. Ciliwung at 8.5 m. Kampung Melayu and Jatinegara severely inundated.",
    },
    "floods2007": {
        "label": "🔴 Great Flood — Feb 2007",
        "color": "#ef4444",
        "rainfall_mm_hr": 58, "duration_hr": 14,
        "ciliwung_m": 11.5, "sea_surge_m": 1.1, "drainage_pct": 18,
        "description": "Worst floods in living memory. 70% of Jakarta underwater. 80 deaths, 590,000 displaced. $900M damage. Ciliwung at 11.5 m — well above danger level.",
    },
    "catastrophic": {
        "label": "🌀 Extreme — Sinking City Scenario",
        "color": "#a855f7",
        "rainfall_mm_hr": 80, "duration_hr": 20,
        "ciliwung_m": 14.0, "sea_surge_m": 2.5, "drainage_pct": 5,
        "description": "Hypothetical extreme event compounded by 25 cm/yr subsidence in north Jakarta. Java Sea surge overwhelms coastal defences. Near-total drainage failure across 13 rivers.",
    },
}

# ── Road vulnerability ─────────────────────────────────────────────────────────
_ROAD_VULNERABILITY: dict[str, float] = {
    "trunk": 0.10, "trunk_link": 0.12,
    "primary": 0.15, "primary_link": 0.18,
    "secondary": 0.30, "secondary_link": 0.33,
    "tertiary": 0.50, "tertiary_link": 0.52,
    "residential": 0.75, "unclassified": 0.80,
    "service": 0.70, "living_street": 0.90, "road": 0.65,
}


def _street_vulnerability(street: dict) -> float:
    base      = _ROAD_VULNERABILITY.get(street.get("highway", "unclassified"), 0.65)
    name_hash = sum(ord(c) for c in street.get("name", "x")) % 100 / 100.0
    variation = (name_hash - 0.5) * 0.35
    return max(0.05, min(0.98, base + variation))


def _depth_color(depth_in: float) -> str:
    stops = [
        (0.0,  (16,  185, 129)),
        (1.0,  (250, 204,  21)),
        (6.0,  (239,  68,  68)),
        (12.0, (127,  29,  29)),
    ]
    depth_in = max(0.0, depth_in)
    for i in range(len(stops) - 1):
        d0, c0 = stops[i]
        d1, c1 = stops[i + 1]
        if depth_in <= d1:
            t = (depth_in - d0) / (d1 - d0)
            r = int(c0[0] + t * (c1[0] - c0[0]))
            g = int(c0[1] + t * (c1[1] - c0[1]))
            b = int(c0[2] + t * (c1[2] - c0[2]))
            return f"#{r:02x}{g:02x}{b:02x}"
    return f"#{stops[-1][1][0]:02x}{stops[-1][1][1]:02x}{stops[-1][1][2]:02x}"


def _depth_label(depth_in: float) -> tuple[str, str, str]:
    color = _depth_color(depth_in)
    if depth_in >= 12: return "SEVERE",   f"~{depth_in:.1f} in — severe flooding",         color
    if depth_in >= 6:  return "MAJOR",    f"~{depth_in:.1f} in — Turn Around Don't Drown", color
    if depth_in >= 1:  return "FLOODING", f"~{depth_in:.1f} in — use extreme caution",     color
    if depth_in >= 0.3:return "WET",      f"~{depth_in:.1f} in — minor standing water",    color
    return "CLEAR", "Passable", color


def _passability(depth_in: float) -> str:
    if depth_in >= 6:   return "🔴 Turn Around Don't Drown"
    if depth_in >= 1:   return "🟠 Use extreme caution"
    if depth_in >= 0.3: return "🟡 Minor standing water"
    return "🟢 Passable"


# ── Data fetchers ──────────────────────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def get_open_meteo() -> dict:
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": JAKARTA_LAT, "longitude": JAKARTA_LON,
                "current": "precipitation,rain,wind_speed_10m,weather_code",
                "hourly": "precipitation_probability,precipitation,wind_speed_10m",
                "timezone": "Asia/Jakarta", "forecast_days": 1,
            },
            headers=_HEADERS, timeout=12,
        )
        if r.ok:
            return r.json()
    except Exception:
        pass
    return {}


@st.cache_data(ttl=86400, show_spinner=False)
def get_osm_streets(neighborhood: str) -> list[dict]:
    info = NEIGHBORHOODS.get(neighborhood, {})
    if not info:
        return []
    lat, lon = info["lat"], info["lon"]
    delta = 0.018
    bbox  = f"{lat-delta},{lon-delta},{lat+delta},{lon+delta}"
    query = f"""
    [out:json][timeout:60][maxsize:536870912];
    (way["highway"~"trunk|primary|secondary|tertiary|residential|unclassified|service|living_street|road"]({bbox}););
    out body geom qt;
    """
    try:
        r = requests.post("https://overpass-api.de/api/interpreter",
                          data={"data": query}, headers=_HEADERS, timeout=70)
        if not r.ok:
            return []
        streets = []
        for el in r.json().get("elements", []):
            geom = el.get("geometry", [])
            if len(geom) < 2:
                continue
            tags   = el.get("tags", {})
            coords = [[g["lat"], g["lon"]] for g in geom]
            mid    = len(coords) // 2
            streets.append({
                "name":    tags.get("name:en") or tags.get("name") or "Unnamed road",
                "highway": tags.get("highway", "unclassified"),
                "coords":  coords,
                "mid_lat": coords[mid][0],
                "mid_lon": coords[mid][1],
            })
        return streets
    except Exception:
        return []


# ── Scoring ────────────────────────────────────────────────────────────────────

def score_streets(streets: list[dict], base_in: float, station: dict | None,
                  subsidence_cm_yr: float = 10.0) -> list[dict]:
    if not streets:
        return []
    # Subsidence amplifier — north Jakarta sinking 25 cm/yr compounds flood depth
    sub_factor = 1.0 + (subsidence_cm_yr / 25.0) * 0.3
    adjusted   = base_in * sub_factor
    if station and station.get("status") == "DEGRADED":
        op = station.get("capacity_pct", 100) / 100
        adjusted *= (1.0 + (1.0 - op) * 0.5)
    scored = []
    for s in streets:
        vuln     = _street_vulnerability(s)
        depth_in = round(adjusted * vuln, 2)
        status, label, color = _depth_label(depth_in)
        scored.append({**s, "depth_in": depth_in, "flood_status": status,
                       "depth_label": label, "passability": _passability(depth_in), "color": color})
    scored.sort(key=lambda x: x["depth_in"], reverse=True)
    return scored


# ── Weather parsing ────────────────────────────────────────────────────────────

def _parse_weather(raw: dict) -> dict:
    cur    = raw.get("current", {})
    hourly = raw.get("hourly", {})
    month  = datetime.now(timezone.utc).month
    return {
        "precip_now_mm":  float(cur.get("precipitation", 0) or 0),
        "wind_kmh":       float(cur.get("wind_speed_10m", 0) or 0),
        "weather_code":   int(cur.get("weather_code", 0) or 0),
        "wet_season":     month <= 3 or month >= 11,  # Nov–Mar wet season
        "hours":          hourly.get("time", [])[:12],
        "precip_probs":   [p or 0 for p in hourly.get("precipitation_probability", [])[:12]],
        "precip_amounts": [p or 0 for p in hourly.get("precipitation", [])[:12]],
        "max_prob":       max((p or 0 for p in hourly.get("precipitation_probability", [])[:12]), default=0),
        "total_12h_mm":   sum((p or 0 for p in hourly.get("precipitation", [])[:12])),
    }


def _weather_description(code: int) -> str:
    if code == 0:   return "Clear sky"
    if code <= 3:   return "Partly cloudy"
    if code <= 49:  return "Hazy"
    if code <= 67:  return "Rain"
    if code <= 82:  return "Rain showers"
    if code <= 99:  return "Thunderstorm"
    return "Unknown"


# ── Simulation engine ──────────────────────────────────────────────────────────

def _ciliwung_factor(ciliwung_m: float) -> float:
    """Ciliwung River level backs up Jakarta's 13-river drainage network."""
    if ciliwung_m >= 12.0: return 0.30
    if ciliwung_m >= 10.0: return 0.45
    if ciliwung_m >= 8.0:  return 0.62  # danger threshold ~8 m
    if ciliwung_m >= 6.5:  return 0.80
    return 1.00


def _sea_surge_factor(surge_m: float) -> float:
    """Java Sea surge blocks north Jakarta coastal outfalls."""
    if surge_m >= 2.0: return 0.35
    if surge_m >= 1.2: return 0.55
    if surge_m >= 0.6: return 0.78
    return 1.00


def _project_depth(rainfall_mm_hr: float, duration_hr: float, ciliwung_m: float,
                   surge_m: float, drainage_pct: float, subsidence_cm_yr: float = 10.0) -> float:
    capacity  = 15.0 * (drainage_pct / 100)  # Jakarta design capacity ~15 mm/hr
    cf        = _ciliwung_factor(ciliwung_m)
    sf        = _sea_surge_factor(surge_m)
    effective = capacity * cf * sf
    excess    = max(0.0, rainfall_mm_hr - effective)
    total_mm  = excess * min(duration_hr, 8) + excess * 0.45 * max(0, duration_hr - 8)
    depth_in  = total_mm / 25.4
    # Subsidence amplifier for north coastal areas
    sub_factor = 1.0 + (subsidence_cm_yr / 25.0) * 0.3
    return round(min(depth_in * sub_factor, 40.0), 2)


def _storm_label(rainfall_mm_hr: float) -> tuple[str, str]:
    if rainfall_mm_hr >= 70: return "Extreme — 2007-class event", "#a855f7"
    if rainfall_mm_hr >= 50: return "Severe",                     "#ef4444"
    if rainfall_mm_hr >= 35: return "Moderate–Severe",            "#f97316"
    if rainfall_mm_hr >= 20: return "Moderate",                   "#f59e0b"
    return                          "Minor",                       "#10b981"


def _build_timeline(rainfall_mm_hr: float, duration_hr: float, ciliwung_m: float,
                    surge_m: float, drainage_pct: float) -> list[dict]:
    capacity = 15.0 * (drainage_pct / 100) * _ciliwung_factor(ciliwung_m) * _sea_surge_factor(surge_m)
    excess   = max(0.0, rainfall_mm_hr - capacity)
    accum    = 0.0
    rows     = []
    for hr in range(int(duration_hr) + 6):
        if hr < duration_hr:
            accum += excess / 25.4
        else:
            accum = max(0.0, accum - capacity * 0.18 / 25.4)  # slow drainage — flat city
        rows.append({"hour": hr, "depth_in": round(min(accum, 40.0), 2)})
    return rows


# ── Main app ───────────────────────────────────────────────────────────────────

st.title("🌊 WaterLine Jakarta")
st.caption("Real-time flood risk intelligence for Jakarta · Open-Meteo · OpenStreetMap · BPBD")

with st.spinner("Fetching live weather from Open-Meteo…"):
    raw_weather = get_open_meteo()

wx = _parse_weather(raw_weather)

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        "<a href='http://localhost:8500' target='_blank' style='display:flex;"
        "align-items:center;justify-content:space-between;background:#0f172a;"
        "border:1px solid #334155;border-radius:8px;padding:8px 12px;"
        "text-decoration:none;margin-bottom:10px;'>"
        "<span style='color:#0ea5e9;font-size:0.82rem;font-weight:600;'>← WaterLine Global</span>"
        "<span style='color:#475569;font-size:0.72rem;'>5 of 8</span>"
        "</a>",
        unsafe_allow_html=True,
    )
    st.markdown("### WaterLine Jakarta")
    st.caption("Badan Penanggulangan Bencana Daerah")

    neighborhood  = st.selectbox("District", list(NEIGHBORHOODS.keys()), index=0)
    nbhd_info     = NEIGHBORHOODS[neighborhood]
    sub_rate      = nbhd_info["subsidence_cm_yr"]
    station_id    = NEIGHBORHOOD_STATION.get(neighborhood)
    station       = next((s for s in BPBD_STATIONS if s["id"] == station_id), None)

    st.divider()
    st.markdown("**Current Conditions**")

    if wx["wet_season"]:
        st.warning("🌧️ Wet season active (Nov–Mar)")
    else:
        st.info("☀️ Dry season")

    st.metric("Rainfall (now)",  f"{wx['precip_now_mm']:.1f} mm/hr")
    st.metric("Wind Speed",      f"{wx['wind_kmh']:.0f} km/h")
    st.metric("12h Precip",      f"{wx['total_12h_mm']:.1f} mm")
    st.metric("Conditions",      _weather_description(wx["weather_code"]))

    st.divider()
    st.markdown("**Land Subsidence**")
    sub_color = "#ef4444" if sub_rate >= 20 else "#f59e0b" if sub_rate >= 12 else "#10b981"
    st.markdown(
        f"<div style='background:#1e293b;border-left:3px solid {sub_color};"
        f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.85rem;'>"
        f"<b style='color:{sub_color};'>{neighborhood}</b><br>"
        f"Sinking at <b style='color:{sub_color};'>{sub_rate} cm/yr</b><br>"
        f"<span style='color:#94a3b8;font-size:0.78rem;'>North Jakarta avg: 25 cm/yr</span>"
        f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown("**Ciliwung River** *(demo)*")
    cil_level = 7.5 if wx["precip_now_mm"] > 10 else 5.2
    cil_color = "#ef4444" if cil_level >= 8.0 else "#f59e0b" if cil_level >= 6.5 else "#10b981"
    st.markdown(
        f"<div style='background:#1e293b;border-left:3px solid {cil_color};"
        f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.85rem;'>"
        f"<b style='color:{cil_color};'>{'⚠️ ELEVATED' if cil_level >= 6.5 else 'NORMAL'}</b><br>"
        f"Water level: <b>{cil_level:.1f} m</b> (danger: 8.0 m)<br>"
        f"Trend: {'↑ Rising' if wx['precip_now_mm'] > 5 else '→ Stable'}"
        f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown("**BPBD Station**")
    if station:
        sc = "#10b981" if station["status"] == "OPERATIONAL" else "#f59e0b"
        st.markdown(
            f"<div style='background:#1e293b;border-left:3px solid {sc};"
            f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.82rem;'>"
            f"<b style='color:#f1f5f9;'>{station['name']}</b><br>"
            f"<span style='color:{sc};font-weight:700;'>{station['status']}</span><br>"
            f"Capacity: <b style='color:#f1f5f9;'>{station['capacity_pct']}%</b>"
            f"</div>", unsafe_allow_html=True)

    st.divider()
    st.caption("Data: Open-Meteo · OSM · BPBD (demo)")
    st.caption("WaterLine Global · Tulane Freeman School")

# ── Tabs ───────────────────────────────────────────────────────────────────────
tab_map, tab_dash, tab_sim = st.tabs(["🗺️ Risk Map", "📊 Dashboard", "⛈️ Simulator"])

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — RISK MAP
# ═══════════════════════════════════════════════════════════════════════════════
with tab_map:
    col_map, col_list = st.columns([3, 1])

    with col_map:
        with st.spinner(f"Loading streets for {neighborhood}…"):
            streets = get_osm_streets(neighborhood)

        capacity = 15.0
        excess   = max(0.0, wx["precip_now_mm"] - capacity)
        base_in  = round(min(excess / 25.4 * 1.5, 15.0), 2)
        scored   = score_streets(streets, base_in, station, sub_rate)

        m = folium.Map(location=[nbhd_info["lat"], nbhd_info["lon"]],
                       zoom_start=15, tiles="CartoDB positron")

        for s in scored:
            weight = 7 if s["depth_in"] >= 6 else 5 if s["depth_in"] >= 1 else 4
            folium.PolyLine(
                s["coords"], color=s["color"], weight=weight, opacity=0.9,
                tooltip=f"{s['name']} — {s['depth_label']}",
                popup=folium.Popup(
                    f"<div style='font-size:13px;color:#0f172a;min-width:200px;'>"
                    f"<b style='font-size:14px;'>{s['name']}</b><br>"
                    f"<span style='color:#64748b;'>{s['highway'].replace('_',' ').title()}</span><br><br>"
                    f"<b>Flood depth:</b> {s['depth_label']}<br>"
                    f"<b>Passability:</b> {s['passability']}"
                    f"</div>", max_width=260),
            ).add_to(m)

        for ps in BPBD_STATIONS:
            sc = "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            folium.CircleMarker(
                location=[ps["lat"], ps["lon"]], radius=8,
                color=sc, fill=True, fill_color=sc, fill_opacity=0.9,
                tooltip=f"💧 {ps['name']}",
                popup=folium.Popup(
                    f"<div style='color:#0f172a;font-size:12px;'>"
                    f"<b>{ps['name']}</b><br>Status: <b>{ps['status']}</b><br>"
                    f"Capacity: {ps['capacity_pct']}%</div>", max_width=200),
            ).add_to(m)

        folium.Marker(
            location=[nbhd_info["lat"], nbhd_info["lon"]],
            popup=f"<b>{neighborhood}</b><br>Zone: {nbhd_info['zone']}<br>Subsidence: {sub_rate} cm/yr",
            tooltip=neighborhood,
            icon=folium.Icon(color="blue", icon="info-sign"),
        ).add_to(m)

        m.get_root().html.add_child(folium.Element("""
        <div style='position:fixed;bottom:30px;left:30px;z-index:9999;
                    background:white;border:1px solid #e2e8f0;border-radius:8px;
                    padding:10px 14px;font-size:12px;color:#0f172a;box-shadow:0 2px 8px rgba(0,0,0,0.1);'>
          <b>Street Flood Depth</b><br>
          <div style='margin:5px 0;height:12px;width:150px;border-radius:4px;
                      background:linear-gradient(to right,#10b981,#face15,#ef4444,#7f1d1d);'></div>
          <div style='display:flex;justify-content:space-between;width:150px;font-size:10px;color:#64748b;'>
            <span>Dry</span><span>1 in</span><span>6 in</span><span>12+ in</span>
          </div>
          <hr style='margin:6px 0;border-color:#e2e8f0;'>
          <span style='color:#10b981;'>●</span> BPBD Station — OK &nbsp;
          <span style='color:#f59e0b;'>●</span> Degraded
        </div>"""))
        st_folium(m, width=None, height=540, returned_objects=[])

    with col_list:
        st.markdown(f"**Streets in {neighborhood}**")
        st.caption(f"{len(scored)} segments · Subsidence {sub_rate} cm/yr")
        at_risk = [s for s in scored if s["depth_in"] >= 0.3]
        if at_risk:
            st.error(f"⚠️ {len(at_risk)} streets with standing water")
        else:
            st.success("All streets currently passable")
        for s in scored[:12]:
            sc = s["color"]
            st.markdown(
                f"<div style='background:#1e293b;border-left:3px solid {sc};"
                f"border-radius:0 6px 6px 0;padding:6px 10px;margin-bottom:5px;font-size:0.78rem;'>"
                f"<b style='color:#f1f5f9;'>{s['name'][:28]}</b><br>"
                f"<span style='color:#94a3b8;'>{s['depth_label']}</span><br>"
                f"<span style='color:#64748b;'>{s['passability']}</span>"
                f"</div>", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
with tab_dash:
    m1, m2, m3, m4, m5 = st.columns(5)
    risk_score = nbhd_info["risk_base"]
    if wx["precip_now_mm"] > 30:  risk_score = min(100, risk_score + 15)
    elif wx["precip_now_mm"] > 15: risk_score = min(100, risk_score + 8)
    if wx["wet_season"]:           risk_score = min(100, risk_score + 5)
    if sub_rate >= 20:             risk_score = min(100, risk_score + 8)

    if risk_score >= 75:   rl, rc = "CRITICAL", "#a855f7"
    elif risk_score >= 50: rl, rc = "HIGH",     "#ef4444"
    elif risk_score >= 25: rl, rc = "MODERATE", "#f59e0b"
    else:                  rl, rc = "LOW",       "#10b981"

    m1.metric("Flood Risk",     rl)
    m2.metric("Rain Now",       f"{wx['precip_now_mm']:.1f} mm/hr")
    m3.metric("Wind",           f"{wx['wind_kmh']:.0f} km/h")
    m4.metric("12h Total",      f"{wx['total_12h_mm']:.1f} mm")
    m5.metric("Subsidence",     f"{sub_rate} cm/yr")

    st.divider()
    st.subheader("12-Hour Precipitation Forecast")
    if wx["hours"]:
        labels = []
        for h in wx["hours"]:
            try:
                labels.append(datetime.fromisoformat(h).strftime("%H:%M"))
            except Exception:
                labels.append(h[-5:])

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=labels, y=wx["precip_probs"],
            marker_color=["#ef4444" if p >= 70 else "#f59e0b" if p >= 40 else "#0ea5e9" for p in wx["precip_probs"]],
            text=[f"{p:.0f}%" for p in wx["precip_probs"]], textposition="outside",
            hovertemplate="%{x} — %{y}% chance of rain<extra></extra>",
        ))
        fig.add_trace(go.Scatter(
            x=labels, y=wx["precip_amounts"], name="Precip (mm)", yaxis="y2",
            mode="lines+markers", line=dict(color="#7c3aed", width=2),
        ))
        fig.add_hline(y=70, line_dash="dash", line_color="#ef4444",
                      annotation_text="High risk", annotation_position="right")
        fig.update_layout(
            paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc", font_color="#0f172a",
            height=240, margin=dict(l=10, r=80, t=10, b=20),
            yaxis=dict(title="Precip %", range=[0, 120]),
            yaxis2=dict(title="mm", overlaying="y", side="right"),
            legend=dict(orientation="h", x=0, y=1.1), showlegend=True,
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Forecast unavailable.")

    st.divider()
    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("BPBD Drainage Stations")
        for ps in BPBD_STATIONS:
            sc = "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-top:3px solid {sc};border-radius:8px;padding:10px 12px;"
                f"margin-bottom:8px;font-size:0.82rem;'>"
                f"<b style='color:#f1f5f9;'>{ps['name']}</b> "
                f"<span style='color:{sc};font-weight:700;'>{ps['status']}</span><br>"
                f"<div style='background:#334155;border-radius:4px;height:6px;margin:6px 0;'>"
                f"<div style='background:{sc};width:{ps['capacity_pct']}%;height:6px;border-radius:4px;'></div></div>"
                f"<span style='color:#94a3b8;'>Capacity: {ps['capacity_pct']}%</span>"
                f"</div>", unsafe_allow_html=True)

    with col_b:
        st.subheader("Jakarta Flood Context")
        st.markdown(
            "<div style='background:#1e293b;border-left:4px solid #ef4444;"
            "border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
            "<b style='color:#ef4444;'>⚠️ The Sinking City</b><br>"
            "<span style='color:#cbd5e1;font-size:0.85rem;'>"
            "North Jakarta is sinking up to 25 cm per year due to groundwater extraction — "
            "the fastest subsidence rate of any major city on earth. Parts of the city are "
            "already below sea level. Jakarta has 13 rivers, all draining north to Java Sea."
            "</span></div>", unsafe_allow_html=True)

        st.markdown("**Notable Flood Events**")
        for ev in HISTORIC_EVENTS:
            intensity = min(int(ev["rain_mm"] / 440 * 100), 100)
            bar_color = "#ef4444" if intensity > 60 else "#f59e0b" if intensity > 30 else "#0ea5e9"
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-radius:8px;padding:8px 12px;margin-bottom:6px;font-size:0.8rem;'>"
                f"<b style='color:#f1f5f9;'>{ev['date']}</b> "
                f"<span style='color:{bar_color};font-weight:700;'>{ev['rain_mm']} mm</span><br>"
                f"<span style='color:#94a3b8;'>{ev['note']}</span>"
                f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown(
        "<div style='background:#f1f5f9;border:1px solid #e2e8f0;border-radius:8px;"
        "padding:12px 16px;font-size:0.82rem;color:#374151;'>"
        "<b>🌍 WaterLine Global Platform</b> — This Jakarta deployment uses Open-Meteo global "
        "weather forecasts and OpenStreetMap streets — the same open-data stack as all WaterLine "
        "city deployments. BPBD station data is representative demo data. A full deployment would "
        "integrate live BMKG telemetry, Ciliwung gauge feeds, and Jakarta's JFMS flood monitoring system."
        "</div>", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — SIMULATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Jakarta Storm Simulator")
    st.caption("Project flood conditions across Jakarta's 13-river drainage network.")

    preset_cols     = st.columns(4)
    selected_preset = st.session_state.get("jkt_preset", None)

    for i, key in enumerate(PRESETS.keys()):
        p = PRESETS[key]
        if preset_cols[i].button(p["label"], key=f"jkt_preset_{key}", use_container_width=True):
            st.session_state["jkt_preset"] = key
            st.rerun()

    if selected_preset and selected_preset in PRESETS:
        pdata  = PRESETS[selected_preset]
        pcolor = pdata["color"]
        st.markdown(
            f"<div style='background:#1e293b;border-left:4px solid {pcolor};"
            f"border-radius:0 8px 8px 0;padding:10px 14px;margin:8px 0;'>"
            f"<b style='color:{pcolor};'>{pdata['label']}</b><br>"
            f"<span style='color:#cbd5e1;font-size:0.85rem;'>{pdata['description']}</span>"
            f"</div>", unsafe_allow_html=True)
        _d = pdata
    else:
        _d = PRESETS["routine"]

    st.divider()
    sc1, sc2 = st.columns(2)
    with sc1:
        sim_rain     = st.slider("Rainfall Intensity (mm/hr)", 0, 120, int(_d["rainfall_mm_hr"]),
                                 help="2007 floods peaked at ~58 mm/hr. BPBD capacity: ~15 mm/hr.")
        sim_ciliwung = st.slider("Ciliwung River Level (m)", 0.0, 15.0, float(_d["ciliwung_m"]), step=0.1,
                                 help="Danger threshold: 8.0 m. 2007 floods: 11.5 m.")
        sim_drainage = st.slider("BPBD Drainage Capacity (%)", 0, 100, int(_d["drainage_pct"]),
                                 help="100% = all BPBD pump stations fully operational.")
    with sc2:
        sim_duration = st.slider("Storm Duration (hours)", 1, 24, int(_d["duration_hr"]))
        sim_surge    = st.slider("Java Sea Surge (m)", 0.0, 3.0, float(_d["sea_surge_m"]), step=0.1,
                                 help="Surge above 1.2 m blocks north Jakarta coastal outfall gates.")

    sim_sub   = nbhd_info["subsidence_cm_yr"]
    sim_base  = _project_depth(sim_rain, sim_duration, sim_ciliwung, sim_surge, sim_drainage, sim_sub)
    cf        = _ciliwung_factor(sim_ciliwung)
    sf        = _sea_surge_factor(sim_surge)
    storm_lbl, storm_color = _storm_label(sim_rain)

    st.divider()
    sm1, sm2, sm3, sm4, sm5 = st.columns(5)
    sm1.metric("Peak Depth",    f"{sim_base:.1f} in")
    sm2.metric("Rainfall",      f"{sim_rain} mm/hr")
    sm3.metric("Ciliwung",      f"{sim_ciliwung:.1f} m",
               delta="⚠️ DANGER" if sim_ciliwung >= 8.0 else "Normal",
               delta_color="inverse" if sim_ciliwung >= 8.0 else "normal")
    sm4.metric("Java Sea Surge",f"{sim_surge:.1f} m")
    sm5.metric("Subsidence",    f"{sim_sub} cm/yr")

    st.markdown(
        f"<div style='background:#1e293b;border-left:4px solid {storm_color};"
        f"border-radius:0 8px 8px 0;padding:8px 14px;margin:6px 0;'>"
        f"<b style='color:{storm_color};'>⛈️ {storm_lbl}</b>"
        f"<span style='color:#cbd5e1;font-size:0.85rem;'> &nbsp;·&nbsp; "
        f"Ciliwung backpressure: {round((1-cf)*100):.0f}% drainage reduction &nbsp;·&nbsp; "
        f"Java Sea surge reduction: {round((1-sf)*100):.0f}% &nbsp;·&nbsp; "
        f"Subsidence amplifier: +{round((sim_sub/25)*30):.0f}%"
        f"</span></div>", unsafe_allow_html=True)

    if sim_ciliwung >= 8.0:
        st.error("⚠️ Ciliwung at danger level — backflow into storm drains expected. North Jakarta coastal districts face severe inundation compounded by land subsidence.")

    if sim_surge >= 1.2:
        st.warning("⚠️ Java Sea surge blocking coastal outfall gates — Penjaringan, Pluit, and Muara Baru drainage severely impaired.")

    st.divider()
    smap_col, slist_col = st.columns([3, 1])

    with smap_col:
        st.markdown(f"**Projected street flooding — {neighborhood}**")
        with st.spinner("Computing street flood depths…"):
            sim_streets = get_osm_streets(neighborhood)
        sim_scored = score_streets(sim_streets, sim_base, station, sim_sub)

        sim_map = folium.Map(location=[nbhd_info["lat"], nbhd_info["lon"]],
                             zoom_start=15, tiles="CartoDB positron")
        for s in sim_scored:
            weight = 8 if s["depth_in"] >= 6 else 6 if s["depth_in"] >= 1 else 4
            folium.PolyLine(
                s["coords"], color=s["color"], weight=weight, opacity=0.9,
                tooltip=f"{s['name']} — {s['depth_label']}",
                popup=folium.Popup(
                    f"<div style='font-size:13px;color:#0f172a;min-width:190px;'>"
                    f"<b>{s['name']}</b><br>"
                    f"<span style='color:#64748b;'>{s['highway'].replace('_',' ').title()}</span><br><br>"
                    f"<b>Sim depth:</b> {s['depth_label']}<br>"
                    f"<b>Passability:</b> {s['passability']}"
                    f"</div>", max_width=240),
            ).add_to(sim_map)

        for ps in BPBD_STATIONS:
            sc_color = "#f59e0b" if sim_drainage < 50 else "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            folium.CircleMarker(
                location=[ps["lat"], ps["lon"]], radius=8,
                color=sc_color, fill=True, fill_color=sc_color, fill_opacity=0.9,
                tooltip=f"💧 {ps['name']} — {round(ps['capacity_pct']*sim_drainage/100)}% sim capacity",
            ).add_to(sim_map)

        sim_map.get_root().html.add_child(folium.Element("""
        <div style='position:fixed;bottom:30px;left:30px;z-index:9999;
                    background:white;border:1px solid #e2e8f0;border-radius:8px;
                    padding:10px 14px;font-size:12px;color:#0f172a;box-shadow:0 2px 8px rgba(0,0,0,0.1);'>
          <b>Simulated Flood Depth</b><br>
          <div style='margin:5px 0;height:12px;width:150px;border-radius:4px;
                      background:linear-gradient(to right,#10b981,#face15,#ef4444,#7f1d1d);'></div>
          <div style='display:flex;justify-content:space-between;width:150px;font-size:10px;color:#64748b;'>
            <span>Dry</span><span>1 in</span><span>6 in</span><span>12+ in</span>
          </div>
        </div>"""))
        st_folium(sim_map, width=None, height=500, returned_objects=[])

    with slist_col:
        st.markdown("**Worst-affected streets**")
        flooded = [s for s in sim_scored if s["depth_in"] >= 1.0]
        if flooded:
            st.error(f"🔴 {len(flooded)} streets flooding")
        elif any(s["depth_in"] >= 0.3 for s in sim_scored):
            st.warning(f"🟡 Standing water on {sum(1 for s in sim_scored if s['depth_in'] >= 0.3)} streets")
        else:
            st.success("All streets passable")
        for s in sim_scored[:14]:
            sc = s["color"]
            st.markdown(
                f"<div style='background:#1e293b;border-left:3px solid {sc};"
                f"border-radius:0 6px 6px 0;padding:5px 9px;margin-bottom:4px;font-size:0.76rem;'>"
                f"<b style='color:#f1f5f9;'>{s['name'][:26]}</b><br>"
                f"<span style='color:#94a3b8;'>{s['depth_label']}</span>"
                f"</div>", unsafe_allow_html=True)

    st.divider()
    st.subheader("Projected Flood Timeline")
    timeline = _build_timeline(sim_rain, sim_duration, sim_ciliwung, sim_surge, sim_drainage)
    df_tl    = pd.DataFrame(timeline)

    fig_tl = go.Figure()
    fig_tl.add_trace(go.Scatter(
        x=df_tl["hour"], y=df_tl["depth_in"], mode="lines+markers",
        fill="tozeroy", fillcolor="rgba(14,165,233,0.15)",
        line=dict(color="#0ea5e9", width=2.5),
        hovertemplate="Hour %{x} — %{y:.1f} in<extra></extra>",
    ))
    fig_tl.add_hline(y=1,  line_dash="dot", line_color="#f59e0b",  annotation_text='1 in',  annotation_position="right")
    fig_tl.add_hline(y=6,  line_dash="dot", line_color="#f97316",  annotation_text='6 in',  annotation_position="right")
    fig_tl.add_hline(y=12, line_dash="dot", line_color="#ef4444",  annotation_text='12 in', annotation_position="right")
    fig_tl.add_vrect(x0=0, x1=sim_duration, fillcolor="rgba(239,68,68,0.07)",
                     layer="below", line_width=0,
                     annotation_text="Storm active", annotation_position="top left")
    fig_tl.update_layout(
        paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc", font_color="#0f172a",
        height=380, margin=dict(l=20, r=130, t=30, b=20),
        xaxis_title="Hours into storm", yaxis_title="Standing water (inches)", showlegend=False,
    )
    st.plotly_chart(fig_tl, use_container_width=True)

    st.subheader("Scenario Comparison")
    comp_rows = []
    for key, p in PRESETS.items():
        d = _project_depth(p["rainfall_mm_hr"], p["duration_hr"],
                           p["ciliwung_m"], p["sea_surge_m"], p["drainage_pct"], sim_sub)
        comp_rows.append({"Scenario": p["label"].split(" ", 1)[1], "Peak depth (in)": d, "_color": p["color"]})
    comp_rows.append({"Scenario": "⚙️ Current Settings", "Peak depth (in)": sim_base, "_color": "#0ea5e9"})

    fig_comp = go.Figure(go.Bar(
        x=[r["Scenario"] for r in comp_rows],
        y=[r["Peak depth (in)"] for r in comp_rows],
        marker_color=[r["_color"] for r in comp_rows],
        text=[f'{r["Peak depth (in)"]:.1f} in' for r in comp_rows],
        textposition="outside",
    ))
    fig_comp.update_layout(
        paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc", font_color="#0f172a",
        height=300, margin=dict(l=10, r=20, t=20, b=80),
        yaxis_title="Peak standing water (inches)", xaxis_tickangle=-20, showlegend=False,
    )
    st.plotly_chart(fig_comp, use_container_width=True)

"""
WaterLine Houston — Flood Resilience Dashboard
Proof-of-concept city deployment for the WaterLine global platform.
Data: NOAA NWS (weather) · USGS (river gauges) · OpenStreetMap (streets)
"""
from __future__ import annotations

from datetime import datetime, timezone

import folium
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from streamlit_folium import st_folium

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="WaterLine Houston",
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
HOUSTON_LAT, HOUSTON_LON = 29.7604, -95.3698
_HEADERS = {"User-Agent": "WaterLineHouston/1.0 (tulane.edu competition)"}

# NOAA grid for Houston (HGX office)
_NOAA_FORECAST_URL = "https://api.weather.gov/gridpoints/HGX/65,97/forecast"
_NOAA_HOURLY_URL   = "https://api.weather.gov/gridpoints/HGX/65,97/forecast/hourly"
_NOAA_ALERTS_URL   = "https://api.weather.gov/alerts/active?zone=TXC201"  # Harris County

# USGS gauges — Buffalo Bayou and Brays Bayou
_USGS_BUFFALO = "08074000"
_USGS_BRAYS   = "08075000"

NEIGHBORHOODS: dict[str, dict] = {
    "Meyerland":      {"lat": 29.6892, "lon": -95.4441, "bayou": "Brays Bayou",   "risk_base": 88},
    "Bellaire":       {"lat": 29.7055, "lon": -95.4585, "bayou": "Brays Bayou",   "risk_base": 82},
    "The Heights":    {"lat": 29.7980, "lon": -95.3985, "bayou": "White Oak Bayou","risk_base": 72},
    "Montrose":       {"lat": 29.7468, "lon": -95.3909, "bayou": "Buffalo Bayou", "risk_base": 65},
    "River Oaks":     {"lat": 29.7468, "lon": -95.4232, "bayou": "Buffalo Bayou", "risk_base": 60},
    "Midtown":        {"lat": 29.7380, "lon": -95.3751, "bayou": "Brays Bayou",   "risk_base": 68},
    "Third Ward":     {"lat": 29.7224, "lon": -95.3617, "bayou": "Brays Bayou",   "risk_base": 75},
    "Westchase":      {"lat": 29.7355, "lon": -95.5568, "bayou": "Brays Bayou",   "risk_base": 70},
    "Memorial":       {"lat": 29.7635, "lon": -95.4719, "bayou": "Buffalo Bayou", "risk_base": 63},
    "Greenspoint":    {"lat": 29.9305, "lon": -95.4138, "bayou": "Greens Bayou",  "risk_base": 78},
}

# Demo Harris County Flood Control drainage stations
HCFCD_STATIONS: list[dict] = [
    {"id": "BC-01", "name": "Buffalo Bayou Control Gate",   "lat": 29.7570, "lon": -95.4012, "capacity_pct": 78,  "status": "OPERATIONAL"},
    {"id": "BC-02", "name": "Brays Bayou Outfall West",     "lat": 29.6940, "lon": -95.4500, "capacity_pct": 62,  "status": "DEGRADED"},
    {"id": "BC-03", "name": "White Oak Bayou Pump Station", "lat": 29.7920, "lon": -95.4010, "capacity_pct": 91,  "status": "OPERATIONAL"},
    {"id": "BC-04", "name": "Sims Bayou Control",           "lat": 29.7100, "lon": -95.3600, "capacity_pct": 85,  "status": "OPERATIONAL"},
    {"id": "BC-05", "name": "Greens Bayou Retention",       "lat": 29.9200, "lon": -95.4100, "capacity_pct": 55,  "status": "DEGRADED"},
    {"id": "BC-06", "name": "Addicks Reservoir Gate",       "lat": 29.7870, "lon": -95.6200, "capacity_pct": 95,  "status": "OPERATIONAL"},
]

NEIGHBORHOOD_STATION: dict[str, str] = {
    "Meyerland": "BC-02", "Bellaire": "BC-02",   "The Heights": "BC-03",
    "Montrose":  "BC-01", "River Oaks": "BC-01", "Midtown": "BC-04",
    "Third Ward":"BC-04", "Westchase": "BC-02",  "Memorial": "BC-01",
    "Greenspoint":"BC-05",
}

HISTORIC_EVENTS = [
    {"date": "Memorial Day, May 2015",  "rain_in": 11.0, "note": "11 in overnight. Buffalo Bayou crested 37 ft. 31 deaths, $35B damage."},
    {"date": "Tax Day, Apr 2016",       "rain_in": 17.0, "note": "17 in in 24 hrs. Brays Bayou record crest. 8 deaths, thousands of homes flooded."},
    {"date": "Hurricane Harvey, Aug 2017","rain_in": 60.0,"note": "60 in over 4 days — most rainfall ever from a US storm. $125B damage. 36 deaths in Harris County."},
    {"date": "Tropical Storm Imelda, Sep 2019","rain_in": 43.0,"note": "43 in in 3 days. $5B damage. Greens Bayou and Brays Bayou both overtopped."},
]

PRESETS: dict[str, dict] = {
    "routine": {
        "label": "🌧️ Routine Heavy Rain",
        "color": "#10b981",
        "rainfall_in_hr": 1.5, "duration_hr": 2,
        "buffalo_ft": 12.0, "brays_ft": 14.0, "drainage_pct": 90,
        "description": "1.5 in/hr for 2 hours. Bayous within normal range. System manages with minor street ponding.",
    },
    "taxday": {
        "label": "⛈️ Tax Day Floods — Apr 2016",
        "color": "#f59e0b",
        "rainfall_in_hr": 3.2, "duration_hr": 6,
        "buffalo_ft": 28.0, "brays_ft": 38.0, "drainage_pct": 55,
        "description": "17 in in 24 hrs. Brays Bayou at record crest. Meyerland and Bellaire severely flooded. 8 deaths.",
    },
    "harvey": {
        "label": "🔴 Hurricane Harvey — Aug 2017",
        "color": "#ef4444",
        "rainfall_in_hr": 6.0, "duration_hr": 12,
        "buffalo_ft": 38.0, "brays_ft": 48.0, "drainage_pct": 15,
        "description": "60 in over 4 days — the most rainfall ever recorded from a US storm. Addicks & Barker reservoirs overflowed. $125B damage.",
    },
    "catastrophic": {
        "label": "🌀 Catastrophic Category 4 Strike",
        "color": "#a855f7",
        "rainfall_in_hr": 9.0, "duration_hr": 18,
        "buffalo_ft": 45.0, "brays_ft": 55.0, "drainage_pct": 5,
        "description": "Hypothetical direct Cat 4 landfall. All bayous well above flood stage. Near-total drainage failure. City-wide evacuation scenario.",
    },
}

# ── Road vulnerability ────────────────────────────────────────────────────────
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
def get_noaa_forecast() -> dict:
    try:
        r = requests.get(_NOAA_FORECAST_URL, headers=_HEADERS, timeout=10)
        if r.ok:
            periods = r.json().get("properties", {}).get("periods", [])
            if periods:
                return periods[0]
    except Exception:
        pass
    return {"shortForecast": "Partly Cloudy", "temperature": 85, "windSpeed": "10 mph",
            "probabilityOfPrecipitation": {"value": 20}}


@st.cache_data(ttl=600, show_spinner=False)
def get_noaa_hourly() -> list[dict]:
    try:
        r = requests.get(_NOAA_HOURLY_URL, headers=_HEADERS, timeout=10)
        if r.ok:
            return r.json().get("properties", {}).get("periods", [])[:12]
    except Exception:
        pass
    return []


@st.cache_data(ttl=300, show_spinner=False)
def get_noaa_alerts() -> list[dict]:
    try:
        r = requests.get(_NOAA_ALERTS_URL, headers=_HEADERS, timeout=10)
        if r.ok:
            return r.json().get("features", [])
    except Exception:
        pass
    return []


@st.cache_data(ttl=300, show_spinner=False)
def get_usgs_gauge(site: str) -> dict:
    try:
        r = requests.get(
            "https://waterservices.usgs.gov/nwis/iv/",
            params={"sites": site, "parameterCd": "00065,00060",
                    "format": "json", "siteStatus": "active"},
            headers=_HEADERS, timeout=10,
        )
        if r.ok:
            ts = r.json().get("value", {}).get("timeSeries", [])
            out = {}
            for series in ts:
                pcode = series["variable"]["variableCode"][0]["value"]
                vals  = series["values"][0]["value"]
                if vals:
                    v = float(vals[-1]["value"])
                    if pcode == "00065": out["stage_ft"] = round(v, 2)
                    if pcode == "00060": out["flow_cfs"]  = round(v, 1)
            return out
    except Exception:
        pass
    return {}


@st.cache_data(ttl=86400, show_spinner=False)
def get_osm_streets(neighborhood: str) -> list[dict]:
    info = NEIGHBORHOODS.get(neighborhood, {})
    if not info:
        return []
    lat, lon = info["lat"], info["lon"]
    delta = 0.020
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
                "name":     tags.get("name") or "Unnamed road",
                "highway":  tags.get("highway", "unclassified"),
                "coords":   coords,
                "mid_lat":  coords[mid][0],
                "mid_lon":  coords[mid][1],
            })
        return streets
    except Exception:
        return []


# ── Scoring ────────────────────────────────────────────────────────────────────

def score_streets(streets: list[dict], base_in: float, station: dict | None) -> list[dict]:
    if not streets:
        return []
    adjusted = base_in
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


# ── Simulation engine ──────────────────────────────────────────────────────────

def _bayou_factor(buffalo_ft: float, brays_ft: float) -> float:
    """High bayou levels restrict storm sewer outfall — backs up street drainage."""
    bf = 1.0
    if buffalo_ft >= 35: bf = 0.45
    elif buffalo_ft >= 28: bf = 0.62
    elif buffalo_ft >= 20: bf = 0.80

    bray = 1.0
    if brays_ft >= 44: bray = 0.40
    elif brays_ft >= 36: bray = 0.58
    elif brays_ft >= 25: bray = 0.78

    return min(bf, bray)


def _project_depth(rainfall_in_hr: float, duration_hr: float,
                   buffalo_ft: float, brays_ft: float, drainage_pct: float) -> float:
    capacity_in_hr = 1.0 * (drainage_pct / 100)  # Houston design capacity ~1 in/hr
    bf = _bayou_factor(buffalo_ft, brays_ft)
    effective_cap = capacity_in_hr * bf
    excess = max(0.0, rainfall_in_hr - effective_cap)
    total  = excess * min(duration_hr, 8) + excess * 0.35 * max(0, duration_hr - 8)
    return round(min(total, 40.0), 2)


def _storm_category(rainfall_in_hr: float) -> tuple[str, str]:
    if rainfall_in_hr >= 8:  return "Catastrophic",       "#a855f7"
    if rainfall_in_hr >= 5:  return "Extreme — Harvey-class", "#ef4444"
    if rainfall_in_hr >= 3:  return "Severe",              "#f97316"
    if rainfall_in_hr >= 1.5:return "Moderate",            "#f59e0b"
    return                          "Minor",                "#10b981"


def _build_timeline(rainfall_in_hr: float, duration_hr: float,
                    buffalo_ft: float, brays_ft: float, drainage_pct: float) -> list[dict]:
    capacity = 1.0 * (drainage_pct / 100) * _bayou_factor(buffalo_ft, brays_ft)
    excess   = max(0.0, rainfall_in_hr - capacity)
    accum    = 0.0
    rows     = []
    for hr in range(int(duration_hr) + 6):
        if hr < duration_hr:
            accum += excess
        else:
            accum = max(0.0, accum - capacity * 0.25)
        rows.append({"hour": hr, "depth_in": round(min(accum, 40.0), 2)})
    return rows


def _base_in_from_precip(forecast: dict) -> float:
    pop = 0
    try:
        pop = float(forecast.get("probabilityOfPrecipitation", {}).get("value") or 0)
    except Exception:
        pass
    if pop < 20:
        return 0.0
    rate = max(0.0, (pop - 20) / 80 * 2.5)
    return round(min(rate, 10.0), 1)


# ── Main app ───────────────────────────────────────────────────────────────────

st.title("🌊 WaterLine Houston")
st.caption("Real-time flood risk intelligence for Houston · NOAA NWS · USGS · OpenStreetMap")

with st.spinner("Fetching live weather and river data…"):
    forecast  = get_noaa_forecast()
    hourly    = get_noaa_hourly()
    alerts    = get_noaa_alerts()
    buffalo   = get_usgs_gauge(_USGS_BUFFALO)
    brays     = get_usgs_gauge(_USGS_BRAYS)

precip_pop   = float(forecast.get("probabilityOfPrecipitation", {}).get("value") or 0)
wind_str     = forecast.get("windSpeed", "0 mph")
temperature  = forecast.get("temperature", 85)
short_fcst   = forecast.get("shortForecast", "")
base_in      = _base_in_from_precip(forecast)

buffalo_ft   = buffalo.get("stage_ft", 8.5)
brays_ft     = brays.get("stage_ft", 12.0)
buffalo_cfs  = buffalo.get("flow_cfs", 450.0)
if not buffalo or not brays:
    st.warning("⚠️ USGS gauge data unavailable — bayou levels shown are representative defaults, not live readings.")

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        "<a href='http://localhost:8500' target='_blank' style='display:flex;"
        "align-items:center;justify-content:space-between;background:#0f172a;"
        "border:1px solid #334155;border-radius:8px;padding:8px 12px;"
        "text-decoration:none;margin-bottom:10px;'>"
        "<span style='color:#0ea5e9;font-size:0.82rem;font-weight:600;'>← WaterLine Global</span>"
        "<span style='color:#475569;font-size:0.72rem;'>3 of 8</span>"
        "</a>",
        unsafe_allow_html=True,
    )
    st.markdown("### WaterLine Houston")
    st.caption("Harris County Flood Control District")

    neighborhood = st.selectbox("Neighbourhood", list(NEIGHBORHOODS.keys()), index=0)
    nbhd_info    = NEIGHBORHOODS[neighborhood]
    station_id   = NEIGHBORHOOD_STATION.get(neighborhood)
    station      = next((s for s in HCFCD_STATIONS if s["id"] == station_id), None)

    st.divider()
    st.markdown("**Current Conditions**")

    if alerts:
        for a in alerts[:2]:
            evt = a.get("properties", {}).get("event", "")
            st.error(f"⚠️ {evt}")
    else:
        st.success("No active flood alerts")

    st.metric("Precip Probability", f"{precip_pop:.0f}%")
    st.metric("Temperature",        f"{temperature}°F")
    st.metric("Wind",               wind_str)
    st.metric("Conditions",         short_fcst[:30] if short_fcst else "—")

    st.divider()
    st.markdown("**Bayou Levels (USGS)**")

    def _bayou_card(name: str, stage_ft: float, flood_stage: float):
        ratio = stage_ft / flood_stage
        color = "#ef4444" if ratio >= 1.0 else "#f59e0b" if ratio >= 0.75 else "#10b981"
        label = "⚠️ FLOOD STAGE" if ratio >= 1.0 else "ELEVATED" if ratio >= 0.75 else "NORMAL"
        st.markdown(
            f"<div style='background:#1e293b;border-left:3px solid {color};"
            f"border-radius:0 8px 8px 0;padding:8px 12px;margin-bottom:6px;font-size:0.82rem;'>"
            f"<b style='color:#f1f5f9;'>{name}</b><br>"
            f"<span style='color:{color};font-weight:700;'>{label}</span><br>"
            f"Stage: <b style='color:#f1f5f9;'>{stage_ft:.1f} ft</b> (flood: {flood_stage:.0f} ft)"
            f"</div>",
            unsafe_allow_html=True,
        )

    _bayou_card("Buffalo Bayou", buffalo_ft, 26.0)
    _bayou_card("Brays Bayou",   brays_ft,  35.0)

    st.divider()
    st.markdown("**HCFCD Station**")
    if station:
        sc = "#10b981" if station["status"] == "OPERATIONAL" else "#f59e0b"
        st.markdown(
            f"<div style='background:#1e293b;border-left:3px solid {sc};"
            f"border-radius:0 8px 8px 0;padding:8px 12px;font-size:0.82rem;'>"
            f"<b style='color:#f1f5f9;'>{station['name']}</b><br>"
            f"<span style='color:{sc};font-weight:700;'>{station['status']}</span><br>"
            f"Capacity: <b style='color:#f1f5f9;'>{station['capacity_pct']}%</b>"
            f"</div>",
            unsafe_allow_html=True,
        )

    st.divider()
    st.caption("Data: NOAA NWS · USGS · OSM · HCFCD (demo)")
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

        scored = score_streets(streets, base_in, station)

        m = folium.Map(location=[nbhd_info["lat"], nbhd_info["lon"]],
                       zoom_start=15, tiles="CartoDB positron")

        for s in scored:
            weight = 7 if s["depth_in"] >= 6 else 5 if s["depth_in"] >= 1 else 4
            folium.PolyLine(
                s["coords"], color=s["color"], weight=weight, opacity=0.85,
                tooltip=f"{s['name']} — {s['depth_label']}",
                popup=folium.Popup(
                    f"<div style='font-size:13px;color:#0f172a;min-width:200px;'>"
                    f"<b style='font-size:14px;'>{s['name']}</b><br>"
                    f"<span style='color:#64748b;'>{s['highway'].replace('_',' ').title()}</span><br><br>"
                    f"<b>Flood depth:</b> {s['depth_label']}<br>"
                    f"<b>Passability:</b> {s['passability']}"
                    f"</div>", max_width=260),
            ).add_to(m)

        for ps in HCFCD_STATIONS:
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
            popup=f"<b>{neighborhood}</b><br>Bayou: {nbhd_info['bayou']}",
            tooltip=neighborhood,
            icon=folium.Icon(color="blue", icon="info-sign"),
        ).add_to(m)

        legend_html = """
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
          <span style='color:#10b981;'>●</span> HCFCD Station — OK &nbsp;
          <span style='color:#f59e0b;'>●</span> Degraded
        </div>"""
        m.get_root().html.add_child(folium.Element(legend_html))
        st_folium(m, width=None, height=540, returned_objects=[])

    with col_list:
        st.markdown(f"**Streets in {neighborhood}**")
        st.caption(f"{len(scored)} segments · {nbhd_info['bayou']}")
        if not scored:
            st.warning("Street data unavailable — OSM may be unreachable.")
        else:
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
    bf_ratio = buffalo_ft / 26.0
    risk_score = nbhd_info["risk_base"]
    if bf_ratio >= 1.0: risk_score = min(100, risk_score + 20)
    elif bf_ratio >= 0.75: risk_score = min(100, risk_score + 10)
    if precip_pop > 60: risk_score = min(100, risk_score + 10)
    if alerts: risk_score = min(100, risk_score + 15)

    if risk_score >= 75:   rl, rc = "CRITICAL", "#a855f7"
    elif risk_score >= 50: rl, rc = "HIGH",     "#ef4444"
    elif risk_score >= 25: rl, rc = "MODERATE", "#f59e0b"
    else:                  rl, rc = "LOW",       "#10b981"

    m1.metric("Flood Risk",       rl)
    m2.metric("Precip Prob",      f"{precip_pop:.0f}%")
    m3.metric("Buffalo Bayou",    f"{buffalo_ft:.1f} ft")
    m4.metric("Brays Bayou",      f"{brays_ft:.1f} ft")
    m5.metric("Flow (Buffalo)",   f"{buffalo_cfs:,.0f} cfs")

    st.divider()
    st.subheader("12-Hour Precipitation Forecast")
    if hourly:
        labels, probs, temps = [], [], []
        for h in hourly:
            try:
                dt = datetime.fromisoformat(h["startTime"])
                labels.append(dt.strftime("%H:%M"))
            except Exception:
                labels.append("")
            probs.append(float(h.get("probabilityOfPrecipitation", {}).get("value") or 0))
            temps.append(float(h.get("temperature") or 85))

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=labels, y=probs, name="Rain probability (%)",
            marker_color=["#ef4444" if p >= 70 else "#f59e0b" if p >= 40 else "#0ea5e9" for p in probs],
            text=[f"{p:.0f}%" for p in probs], textposition="outside",
            hovertemplate="%{x} — %{y}% chance of rain<extra></extra>",
        ))
        fig.add_hline(y=60, line_dash="dash", line_color="#ef4444",
                      annotation_text="High risk", annotation_position="right")
        fig.update_layout(
            paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc", font_color="#0f172a",
            height=230, margin=dict(l=10, r=80, t=10, b=20),
            yaxis=dict(title="Precip %", range=[0, 120]), showlegend=False,
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Hourly forecast unavailable.")

    st.divider()
    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("HCFCD Drainage Stations")
        for ps in HCFCD_STATIONS:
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
        st.subheader("Houston Flood Context")
        st.markdown(
            "<div style='background:#1e293b;border-left:4px solid #0ea5e9;"
            "border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
            "<b style='color:#0ea5e9;'>🏞️ Bayou City</b><br>"
            "<span style='color:#cbd5e1;font-size:0.85rem;'>"
            "Houston's 22 major bayous drain 2,600 sq miles of flat coastal plain. "
            "Design drainage capacity: ~1 in/hr. When bayous crest, storm sewers back up — "
            "streets flood even with no rain."
            "</span></div>",
            unsafe_allow_html=True,
        )
        st.markdown("**Notable Flood Events**")
        for ev in HISTORIC_EVENTS:
            intensity = min(int(ev["rain_in"] / 60 * 100), 100)
            bar_color = "#ef4444" if intensity > 60 else "#f59e0b" if intensity > 25 else "#0ea5e9"
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-radius:8px;padding:8px 12px;margin-bottom:6px;font-size:0.8rem;'>"
                f"<b style='color:#f1f5f9;'>{ev['date']}</b> "
                f"<span style='color:{bar_color};font-weight:700;'>{ev['rain_in']:.0f} in</span><br>"
                f"<span style='color:#94a3b8;'>{ev['note']}</span>"
                f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown(
        "<div style='background:#f1f5f9;border:1px solid #e2e8f0;border-radius:8px;"
        "padding:12px 16px;font-size:0.82rem;color:#374151;'>"
        "<b>🌍 WaterLine Global Platform</b> — This Houston deployment uses NOAA NWS weather "
        "forecasts and USGS real-time bayou gauge data — the same open-data stack as WaterLine NOLA. "
        "HCFCD drainage station data is representative demo data. A full deployment would integrate "
        "live Harris County Flood Control SCADA feeds."
        "</div>", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — SIMULATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Houston Storm Simulator")
    st.caption("Project flood conditions across Houston's bayou drainage network.")

    preset_cols   = st.columns(4)
    preset_keys   = list(PRESETS.keys())
    selected_preset = st.session_state.get("hou_preset", None)

    for i, key in enumerate(preset_keys):
        p = PRESETS[key]
        if preset_cols[i].button(p["label"], key=f"hou_preset_{key}", use_container_width=True):
            st.session_state["hou_preset"] = key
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
        sim_rain     = st.slider("Rainfall Intensity (in/hr)", 0.0, 12.0, float(_d["rainfall_in_hr"]), step=0.1,
                                 help="Harvey peaked at ~6 in/hr sustained. Design capacity: 1 in/hr.")
        sim_buffalo  = st.slider("Buffalo Bayou Stage (ft)", 0.0, 50.0, float(_d["buffalo_ft"]), step=0.5,
                                 help="Flood stage: 26 ft. Harvey crested at 38 ft.")
        sim_drainage = st.slider("Drainage Capacity (%)", 0, 100, int(_d["drainage_pct"]),
                                 help="100% = all HCFCD infrastructure fully operational.")
    with sc2:
        sim_duration = st.slider("Storm Duration (hours)", 1, 24, int(_d["duration_hr"]))
        sim_brays    = st.slider("Brays Bayou Stage (ft)", 0.0, 60.0, float(_d["brays_ft"]), step=0.5,
                                 help="Flood stage: 35 ft. Tax Day 2016 crested at 41 ft. Harvey: 48 ft.")

    sim_base  = _project_depth(sim_rain, sim_duration, sim_buffalo, sim_brays, sim_drainage)
    bf        = _bayou_factor(sim_buffalo, sim_brays)
    storm_lbl, storm_color = _storm_category(sim_rain)

    st.divider()
    sm1, sm2, sm3, sm4, sm5 = st.columns(5)
    sm1.metric("Peak Depth",     f"{sim_base:.1f} in")
    sm2.metric("Rainfall",       f"{sim_rain:.1f} in/hr")
    sm3.metric("Buffalo Bayou",  f"{sim_buffalo:.0f} ft",
               delta="⚠️ FLOOD" if sim_buffalo >= 26 else "Normal",
               delta_color="inverse" if sim_buffalo >= 26 else "normal")
    sm4.metric("Brays Bayou",    f"{sim_brays:.0f} ft",
               delta="⚠️ FLOOD" if sim_brays >= 35 else "Normal",
               delta_color="inverse" if sim_brays >= 35 else "normal")
    sm5.metric("Drainage",       f"{sim_drainage}%")

    st.markdown(
        f"<div style='background:#1e293b;border-left:4px solid {storm_color};"
        f"border-radius:0 8px 8px 0;padding:8px 14px;margin:6px 0;'>"
        f"<b style='color:{storm_color};'>⛈️ {storm_lbl}</b>"
        f"<span style='color:#cbd5e1;font-size:0.85rem;'> &nbsp;·&nbsp; "
        f"Bayou backpressure reducing drainage by {round((1-bf)*100):.0f}% &nbsp;·&nbsp; "
        f"{'Buffalo at FLOOD STAGE' if sim_buffalo >= 26 else 'Buffalo normal'} &nbsp;·&nbsp; "
        f"{'Brays at FLOOD STAGE' if sim_brays >= 35 else 'Brays normal'}"
        f"</span></div>", unsafe_allow_html=True)

    if sim_buffalo >= 35 or sim_brays >= 44:
        st.error("⚠️ Bayou levels critical — storm sewer backflow expected across multiple neighbourhoods. Evacuation of low-lying areas recommended.")

    st.divider()
    smap_col, slist_col = st.columns([3, 1])

    with smap_col:
        st.markdown(f"**Projected street flooding — {neighborhood}**")
        with st.spinner("Computing street flood depths…"):
            sim_streets = get_osm_streets(neighborhood)
        sim_scored = score_streets(sim_streets, sim_base, station)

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

        for ps in HCFCD_STATIONS:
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
    timeline = _build_timeline(sim_rain, sim_duration, sim_buffalo, sim_brays, sim_drainage)
    df_tl    = pd.DataFrame(timeline)

    fig_tl = go.Figure()
    fig_tl.add_trace(go.Scatter(
        x=df_tl["hour"], y=df_tl["depth_in"], mode="lines+markers",
        fill="tozeroy", fillcolor="rgba(14,165,233,0.15)",
        line=dict(color="#0ea5e9", width=2.5), name="Standing water (in)",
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
        d = _project_depth(p["rainfall_in_hr"], p["duration_hr"],
                           p["buffalo_ft"], p["brays_ft"], p["drainage_pct"])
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

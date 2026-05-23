"""
WaterLine Miami — Flood Resilience Dashboard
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
    page_title="WaterLine Miami",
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
MIAMI_LAT, MIAMI_LON = 25.7617, -80.1918
_HEADERS = {"User-Agent": "WaterLineMiami/1.0 (tulane.edu competition)"}

NEIGHBORHOODS: dict[str, dict] = {
    "Miami Beach":         {"lat": 25.7907, "lon": -80.1300, "zone": "Barrier Island",   "risk_base": 90},
    "Downtown / Brickell": {"lat": 25.7617, "lon": -80.1918, "zone": "Urban Core",       "risk_base": 72},
    "Little Havana":       {"lat": 25.7700, "lon": -80.2200, "zone": "Inland",           "risk_base": 65},
    "Wynwood":             {"lat": 25.7995, "lon": -80.1993, "zone": "Urban",            "risk_base": 68},
    "Coral Gables":        {"lat": 25.7215, "lon": -80.2684, "zone": "South Inland",     "risk_base": 52},
    "Liberty City":        {"lat": 25.8290, "lon": -80.2140, "zone": "Northwest",        "risk_base": 78},
    "Coconut Grove":       {"lat": 25.7272, "lon": -80.2381, "zone": "Coastal",          "risk_base": 70},
    "Little Haiti":        {"lat": 25.8178, "lon": -80.1950, "zone": "North",            "risk_base": 82},
    "Overtown":            {"lat": 25.7870, "lon": -80.2020, "zone": "Urban Core",       "risk_base": 80},
    "Hialeah":             {"lat": 25.8576, "lon": -80.2781, "zone": "Inland",           "risk_base": 62},
}

COASTAL_NEIGHBORHOODS = {"Miami Beach", "Downtown / Brickell", "Coconut Grove", "Overtown"}

# South Florida Water Management District / Miami-Dade demo stations
SFWMD_STATIONS: list[dict] = [
    {"id": "SFWMD-S25",    "name": "S-25 Miami Canal Control",     "lat": 25.7800, "lon": -80.2300, "capacity_pct": 72,  "status": "OPERATIONAL"},
    {"id": "SFWMD-S26",    "name": "S-26 Tamiami Canal Gate",      "lat": 25.7600, "lon": -80.2800, "capacity_pct": 58,  "status": "OPERATIONAL"},
    {"id": "SFWMD-G54",    "name": "G-54 Biscayne Bay Outlet",     "lat": 25.7500, "lon": -80.1700, "capacity_pct": 85,  "status": "OPERATIONAL"},
    {"id": "MDDERM-01",    "name": "Miami-Dade DERM Station 1",    "lat": 25.8100, "lon": -80.1900, "capacity_pct": 61,  "status": "OPERATIONAL"},
    {"id": "MDDERM-02",    "name": "Miami-Dade DERM Station 2",    "lat": 25.7300, "lon": -80.2500, "capacity_pct": 44,  "status": "DEGRADED"},
    {"id": "NOAA-8723170", "name": "NOAA Virginia Key Tide Gauge", "lat": 25.7314, "lon": -80.1619, "capacity_pct": 90,  "status": "OPERATIONAL"},
]

NEIGHBORHOOD_STATION: dict[str, str] = {
    "Miami Beach":         "NOAA-8723170", "Downtown / Brickell": "SFWMD-G54",
    "Little Havana":       "SFWMD-S25",    "Wynwood":             "SFWMD-S25",
    "Coral Gables":        "SFWMD-S26",    "Liberty City":        "MDDERM-01",
    "Coconut Grove":       "SFWMD-G54",    "Little Haiti":        "MDDERM-01",
    "Overtown":            "SFWMD-G54",    "Hialeah":             "MDDERM-02",
}

HISTORIC_EVENTS = [
    {"date": "Aug 1992",  "rain_mm": 280, "note": "Hurricane Andrew (Cat 5). Landfall in Homestead. $27.3B damage, 65 deaths. Completely reshaped Florida's building codes."},
    {"date": "Oct 2005",  "rain_mm": 310, "note": "Hurricane Wilma — fastest intensifying Atlantic hurricane on record. Flooded Miami streets; power outages for weeks across Miami-Dade."},
    {"date": "Sep 2017",  "rain_mm": 380, "note": "Hurricane Irma (Cat 4 at landfall). 6.5 ft storm surge in South Florida. $50B+ in damage statewide. Entire Florida Keys evacuated."},
    {"date": "Oct 2021",  "rain_mm": 12,  "note": "King tide event — sunny-day flooding in Miami Beach and Brickell with zero rainfall. Sea level rise is making these events routine."},
]

PRESETS: dict[str, dict] = {
    "routine": {
        "label": "🌧️ Summer Afternoon Storm",
        "color": "#10b981",
        "rainfall_mm_hr": 20, "duration_hr": 2,
        "tide_ft": 2.5, "surge_ft": 0.0, "drainage_pct": 90,
        "description": "Typical Miami convective afternoon storm at 20 mm/hr. SFWMD pumping fully operational. Localized street flooding, clears within hours.",
    },
    "kingtide": {
        "label": "🌙 King Tide Event (Oct 2021)",
        "color": "#f59e0b",
        "rainfall_mm_hr": 2, "duration_hr": 6,
        "tide_ft": 4.2, "surge_ft": 0.5, "drainage_pct": 70,
        "description": "Sunny-day flooding in Miami Beach and Brickell with virtually no rainfall. Tidal backpressure through storm drains inundates low-lying streets. No storm required.",
    },
    "irma2017": {
        "label": "🔴 Hurricane Irma 2017 (Cat 4)",
        "color": "#ef4444",
        "rainfall_mm_hr": 90, "duration_hr": 12,
        "tide_ft": 3.8, "surge_ft": 6.5, "drainage_pct": 25,
        "description": "6.5 ft storm surge combined with 90 mm/hr rainfall. SFWMD overwhelmed. Widespread flooding across Miami-Dade. $50B+ statewide damage.",
    },
    "catastrophic": {
        "label": "🌀 Direct Cat 5 Strike",
        "color": "#a855f7",
        "rainfall_mm_hr": 150, "duration_hr": 18,
        "tide_ft": 4.5, "surge_ft": 15.0, "drainage_pct": 5,
        "description": "Catastrophic scenario: 15 ft storm surge overtops barrier islands. Miami Beach and all coastal zones face complete inundation. Mandatory evacuation of Zones A–C.",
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
    if depth_in >= 12: return "SEVERE",   f"~{depth_in:.1f} in — severe flooding",          color
    if depth_in >= 6:  return "MAJOR",    f"~{depth_in:.1f} in — Turn Around Don't Drown",  color
    if depth_in >= 1:  return "FLOODING", f"~{depth_in:.1f} in — use extreme caution",      color
    if depth_in >= 0.3:return "WET",      f"~{depth_in:.1f} in — minor standing water",     color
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
                "latitude": MIAMI_LAT, "longitude": MIAMI_LON,
                "current": "precipitation,rain,wind_speed_10m,weather_code",
                "hourly": "precipitation_probability,precipitation,wind_speed_10m",
                "timezone": "America/New_York", "forecast_days": 1,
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
                "name":    tags.get("name") or "Unnamed road",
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
                  coastal: bool = False) -> list[dict]:
    if not streets:
        return []
    # Coastal neighborhoods see amplified tidal backpressure
    adjusted = base_in * (1.20 if coastal else 1.0)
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
        "hurricane_season": 6 <= month <= 11,   # Jun–Nov
        "hours":          hourly.get("time", [])[:12],
        "precip_probs":   [p or 0 for p in hourly.get("precipitation_probability", [])[:12]],
        "precip_amounts": [p or 0 for p in hourly.get("precipitation", [])[:12]],
        "max_prob":       max((p or 0 for p in hourly.get("precipitation_probability", [])[:12]), default=0),
        "total_12h_mm":   sum((p or 0 for p in hourly.get("precipitation", [])[:12])),
    }


def _weather_description(code: int) -> str:
    if code == 0:   return "Clear sky"
    if code <= 3:   return "Partly cloudy"
    if code <= 49:  return "Humid / hazy"
    if code <= 67:  return "Rain"
    if code <= 82:  return "Rain showers"
    if code <= 99:  return "Thunderstorm"
    return "Unknown"


# ── Simulation engine ──────────────────────────────────────────────────────────

def _king_tide_factor(tide_ft: float) -> float:
    """High tidal stage backs up Miami's storm drains, reducing outfall capacity."""
    if tide_ft >= 4.5: return 0.22
    if tide_ft >= 4.0: return 0.38
    if tide_ft >= 3.5: return 0.58
    if tide_ft >= 3.0: return 0.80
    return 1.00


def _surge_factor(surge_ft: float) -> float:
    """Storm surge blocks coastal outfall pipes and Biscayne Bay outlets."""
    if surge_ft >= 10.0: return 0.18
    if surge_ft >= 6.0:  return 0.32
    if surge_ft >= 3.0:  return 0.58
    if surge_ft >= 1.0:  return 0.82
    return 1.00


def _tidal_direct_mm(tide_ft: float) -> float:
    """Direct tidal inundation through storm drains — sunny-day flooding."""
    if tide_ft <= 3.0: return 0.0
    if tide_ft <= 3.5: return 25.0
    if tide_ft <= 4.0: return 65.0
    if tide_ft <= 4.5: return 130.0
    return 220.0


def _surge_direct_mm(surge_ft: float) -> float:
    """Direct storm surge inundation above coastal defences."""
    if surge_ft <= 0.5:  return 0.0
    if surge_ft <= 2.0:  return 40.0
    if surge_ft <= 5.0:  return 120.0
    if surge_ft <= 10.0: return 280.0
    return 500.0


def _project_depth(rainfall_mm_hr: float, duration_hr: float, tide_ft: float,
                   surge_ft: float, drainage_pct: float) -> float:
    capacity  = 12.0 * (drainage_pct / 100)   # SFWMD design capacity ~12 mm/hr
    ktf       = _king_tide_factor(tide_ft)
    sf        = _surge_factor(surge_ft)
    effective = capacity * ktf * sf
    excess    = max(0.0, rainfall_mm_hr - effective)
    rain_mm   = excess * min(duration_hr, 6) + excess * 0.4 * max(0, duration_hr - 6)
    tidal_mm  = _tidal_direct_mm(tide_ft) + _surge_direct_mm(surge_ft)
    return round(min((rain_mm + tidal_mm) / 25.4, 30.0), 2)


def _storm_label(surge_ft: float, tide_ft: float) -> tuple[str, str]:
    if surge_ft >= 10.0: return "Catastrophic Surge — Barrier Islands Inundated", "#a855f7"
    if surge_ft >= 5.0:  return "Major Hurricane Storm Surge",                    "#ef4444"
    if surge_ft >= 2.0:  return "Elevated Surge Risk",                            "#f97316"
    if tide_ft >= 4.0:   return "King Tide Flooding Active",                      "#f59e0b"
    return                      "Normal Tidal Conditions",                         "#10b981"


def _build_timeline(rainfall_mm_hr: float, duration_hr: float, tide_ft: float,
                    surge_ft: float, drainage_pct: float) -> list[dict]:
    capacity  = 12.0 * (drainage_pct / 100) * _king_tide_factor(tide_ft) * _surge_factor(surge_ft)
    excess    = max(0.0, rainfall_mm_hr - capacity)
    tidal_in  = (_tidal_direct_mm(tide_ft) + _surge_direct_mm(surge_ft)) / 25.4
    accum     = 0.0
    rows      = []
    for hr in range(int(duration_hr) + 8):
        if hr < duration_hr:
            accum += excess / 25.4
        else:
            accum = max(0.0, accum - capacity * 0.22 / 25.4)  # limestone soil slows drainage
        rows.append({"hour": hr, "depth_in": round(min(accum + tidal_in, 30.0), 2)})
    return rows


# ── Main app ───────────────────────────────────────────────────────────────────

st.title("🌊 WaterLine Miami")
st.caption("Real-time flood risk intelligence for Miami-Dade · Open-Meteo · OpenStreetMap · SFWMD")

with st.spinner("Fetching live weather from Open-Meteo…"):
    raw_weather = get_open_meteo()

wx = _parse_weather(raw_weather)
if not raw_weather:
    st.warning("⚠️ Live weather unavailable — showing dry baseline. Check Open-Meteo connectivity.")

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        "<a href='http://localhost:8500' target='_blank' style='display:flex;"
        "align-items:center;justify-content:space-between;background:#0f172a;"
        "border:1px solid #334155;border-radius:8px;padding:8px 12px;"
        "text-decoration:none;margin-bottom:10px;'>"
        "<span style='color:#0ea5e9;font-size:0.82rem;font-weight:600;'>← WaterLine Global</span>"
        "<span style='color:#475569;font-size:0.72rem;'>7 of 8</span>"
        "</a>",
        unsafe_allow_html=True,
    )
    st.markdown("### WaterLine Miami")
    st.caption("South Florida Water Management District")

    neighborhood = st.selectbox("Neighborhood", list(NEIGHBORHOODS.keys()), index=0)
    nbhd_info    = NEIGHBORHOODS[neighborhood]
    coastal      = neighborhood in COASTAL_NEIGHBORHOODS
    station_id   = NEIGHBORHOOD_STATION.get(neighborhood)
    station      = next((s for s in SFWMD_STATIONS if s["id"] == station_id), None)

    st.divider()
    st.markdown("**Current Conditions**")

    if wx["hurricane_season"]:
        st.warning("🌀 Hurricane season active (Jun–Nov)")
    else:
        st.info("☀️ Lower risk season")

    st.metric("Rainfall (now)",  f"{wx['precip_now_mm']:.1f} mm/hr")
    st.metric("Wind Speed",      f"{wx['wind_kmh']:.0f} km/h")
    st.metric("12h Precip",      f"{wx['total_12h_mm']:.1f} mm")
    st.metric("Conditions",      _weather_description(wx["weather_code"]))

    st.divider()
    st.markdown("**NOAA Virginia Key** *(demo)*")
    tide_level = 2.8 if wx["precip_now_mm"] > 5 else 2.5
    t_color    = "#ef4444" if tide_level >= 4.0 else "#f59e0b" if tide_level >= 3.5 else "#10b981"
    st.markdown(
        f"<div style='background:#1e293b;border-left:3px solid {t_color};"
        f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.85rem;'>"
        f"<b style='color:{t_color};'>{'⚠️ ELEVATED TIDE' if tide_level >= 3.5 else 'NORMAL TIDAL STAGE'}</b><br>"
        f"Stage: <b>{tide_level:.1f} ft</b> (king tide: ≥3.5 ft)<br>"
        f"<span style='color:#94a3b8;font-size:0.78rem;'>King tides: 50+ days/year in Miami Beach</span>"
        f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown("**SFWMD Pump Station**")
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
    st.caption("Data: Open-Meteo · OSM · SFWMD (demo)")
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

        capacity = 12.0
        excess   = max(0.0, wx["precip_now_mm"] - capacity)
        base_in  = round(min(excess / 25.4 * 1.4, 12.0), 2)
        scored   = score_streets(streets, base_in, station, coastal)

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

        for ps in SFWMD_STATIONS:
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
            popup=f"<b>{neighborhood}</b><br>Zone: {nbhd_info['zone']}",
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
          <span style='color:#10b981;'>●</span> SFWMD Station — OK &nbsp;
          <span style='color:#f59e0b;'>●</span> Degraded
        </div>"""))
        st_folium(m, width=None, height=540, returned_objects=[])

    with col_list:
        st.markdown(f"**Streets in {neighborhood}**")
        st.caption(f"{len(scored)} segments · {nbhd_info['zone']}")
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
    risk_score = nbhd_info["risk_base"]
    if wx["precip_now_mm"] > 25:  risk_score = min(100, risk_score + 15)
    elif wx["precip_now_mm"] > 12: risk_score = min(100, risk_score + 8)
    if wx["hurricane_season"]:     risk_score = min(100, risk_score + 5)
    if coastal:                    risk_score = min(100, risk_score + 8)

    if risk_score >= 75:   rl, rc = "CRITICAL", "#a855f7"
    elif risk_score >= 50: rl, rc = "HIGH",     "#ef4444"
    elif risk_score >= 25: rl, rc = "MODERATE", "#f59e0b"
    else:                  rl, rc = "LOW",       "#10b981"

    m1.metric("Flood Risk",    rl)
    m2.metric("Rain Now",      f"{wx['precip_now_mm']:.1f} mm/hr")
    m3.metric("Wind",          f"{wx['wind_kmh']:.0f} km/h")
    m4.metric("12h Total",     f"{wx['total_12h_mm']:.1f} mm")
    m5.metric("Tidal Stage",   f"{tide_level:.1f} ft")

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
            marker_color=["#ef4444" if p >= 70 else "#f59e0b" if p >= 40 else "#0ea5e9"
                          for p in wx["precip_probs"]],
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
        st.subheader("SFWMD Drainage Stations")
        for ps in SFWMD_STATIONS:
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
        st.subheader("Miami Flood Context")
        st.markdown(
            "<div style='background:#1e293b;border-left:4px solid #0ea5e9;"
            "border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
            "<b style='color:#0ea5e9;'>🌊 Compound Flooding</b><br>"
            "<span style='color:#cbd5e1;font-size:0.85rem;'>"
            "Miami faces a uniquely compounded flood threat: storm surge from the Atlantic, "
            "tidal backpressure through porous limestone storm drains, sea level rise of 8+ inches "
            "since 1992, and rainfall from convective storms and hurricanes — all simultaneously. "
            "Miami Beach averages just 4 ft above sea level."
            "</span></div>", unsafe_allow_html=True)

        st.markdown("**Notable Flood Events**")
        for ev in HISTORIC_EVENTS:
            intensity = min(int(ev["rain_mm"] / 380 * 100), 100)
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
        "<b>🌍 WaterLine Global Platform</b> — This Miami deployment uses Open-Meteo global "
        "weather forecasts and OpenStreetMap street data — the same open-data stack as all WaterLine "
        "city deployments. SFWMD station data is representative demo data. A full deployment would "
        "integrate live SFWMD telemetry, NOAA tide gauge feeds, NHC tropical cyclone advisories, "
        "and Miami-Dade County OEM real-time alerts."
        "</div>", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — SIMULATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Miami Storm Simulator")
    st.caption("Model king tide events, hurricane landfalls, and compound flooding across Miami-Dade.")

    preset_cols     = st.columns(4)
    selected_preset = st.session_state.get("mia_preset", None)

    for i, key in enumerate(PRESETS.keys()):
        p = PRESETS[key]
        if preset_cols[i].button(p["label"], key=f"mia_preset_{key}", use_container_width=True):
            st.session_state["mia_preset"] = key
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
        sim_rain     = st.slider("Rainfall Intensity (mm/hr)", 0, 200, int(_d["rainfall_mm_hr"]),
                                 help="Miami afternoon storm: ~20 mm/hr. Hurricane: 90–150+ mm/hr. SFWMD capacity: ~12 mm/hr.")
        sim_tide     = st.slider("Tidal Stage (ft)", 1.5, 5.5, float(_d["tide_ft"]), step=0.1,
                                 help="Normal high tide: ~2.5 ft. King tide: 3.5–4.5 ft. Affects storm drain backpressure.")
        sim_drainage = st.slider("SFWMD Drainage Capacity (%)", 0, 100, int(_d["drainage_pct"]),
                                 help="100% = all SFWMD pump stations fully operational.")
    with sc2:
        sim_duration = st.slider("Storm Duration (hours)", 1, 24, int(_d["duration_hr"]))
        sim_surge    = st.slider("Storm Surge (ft)", 0.0, 20.0, float(_d["surge_ft"]), step=0.5,
                                 help="1992 Andrew: ~17 ft (Homestead). 2017 Irma: 6.5 ft (Monroe County).")

    sim_base   = _project_depth(sim_rain, sim_duration, sim_tide, sim_surge, sim_drainage)
    ktf        = _king_tide_factor(sim_tide)
    sf         = _surge_factor(sim_surge)
    storm_lbl, storm_color = _storm_label(sim_surge, sim_tide)

    st.divider()
    sm1, sm2, sm3, sm4, sm5 = st.columns(5)
    sm1.metric("Peak Depth",      f"{sim_base:.1f} in")
    sm2.metric("Rainfall",        f"{sim_rain} mm/hr")
    sm3.metric("Tidal Stage",     f"{sim_tide:.1f} ft",
               delta="⚠️ KING TIDE" if sim_tide >= 3.5 else "Normal",
               delta_color="inverse" if sim_tide >= 3.5 else "normal")
    sm4.metric("Storm Surge",     f"{sim_surge:.1f} ft")
    sm5.metric("Drainage",        f"{sim_drainage}%",
               delta="⚠️ DEGRADED" if sim_drainage < 25 else "Operational",
               delta_color="inverse" if sim_drainage < 25 else "normal")

    st.markdown(
        f"<div style='background:#1e293b;border-left:4px solid {storm_color};"
        f"border-radius:0 8px 8px 0;padding:8px 14px;margin:6px 0;'>"
        f"<b style='color:{storm_color};'>🌊 {storm_lbl}</b>"
        f"<span style='color:#cbd5e1;font-size:0.85rem;'> &nbsp;·&nbsp; "
        f"Tidal backpressure: {round((1-ktf)*100):.0f}% drain reduction &nbsp;·&nbsp; "
        f"Surge blockage: {round((1-sf)*100):.0f}% &nbsp;·&nbsp; "
        f"King tide direct flood: {_tidal_direct_mm(sim_tide):.0f} mm"
        f"</span></div>", unsafe_allow_html=True)

    if sim_surge >= 10.0:
        st.error("🚨 Catastrophic storm surge — barrier islands inundated. Mandatory evacuation of Zones A, B, and C. Miami Beach and Coconut Grove face complete inundation.")
    elif sim_tide >= 4.0 and sim_rain < 10:
        st.warning("⚠️ King tide flooding active — streets inundating with minimal rainfall. Tidal backpressure through limestone storm drains.")

    st.divider()
    smap_col, slist_col = st.columns([3, 1])

    with smap_col:
        st.markdown(f"**Projected street flooding — {neighborhood}**")
        with st.spinner("Computing street flood depths…"):
            sim_streets = get_osm_streets(neighborhood)
        sim_scored = score_streets(sim_streets, sim_base, station, coastal)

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

        for ps in SFWMD_STATIONS:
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
    timeline = _build_timeline(sim_rain, sim_duration, sim_tide, sim_surge, sim_drainage)
    df_tl    = pd.DataFrame(timeline)

    fig_tl = go.Figure()
    fig_tl.add_trace(go.Scatter(
        x=df_tl["hour"], y=df_tl["depth_in"], mode="lines+markers",
        fill="tozeroy", fillcolor="rgba(14,165,233,0.15)",
        line=dict(color="#0ea5e9", width=2.5),
        hovertemplate="Hour %{x} — %{y:.1f} in<extra></extra>",
    ))
    fig_tl.add_hline(y=1,  line_dash="dot", line_color="#f59e0b", annotation_text="1 in",  annotation_position="right")
    fig_tl.add_hline(y=6,  line_dash="dot", line_color="#f97316", annotation_text="6 in",  annotation_position="right")
    fig_tl.add_hline(y=12, line_dash="dot", line_color="#ef4444", annotation_text="12 in", annotation_position="right")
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
                           p["tide_ft"], p["surge_ft"], p["drainage_pct"])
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

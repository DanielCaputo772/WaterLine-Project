"""
WaterLine Mumbai — Flood Resilience Dashboard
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

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="WaterLine Mumbai",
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
MUMBAI_LAT, MUMBAI_LON = 19.0760, 72.8777
_HEADERS = {"User-Agent": "WaterLineMumbai/1.0 (tulane.edu competition)"}

NEIGHBORHOODS: dict[str, dict] = {
    "Dharavi":   {"lat": 19.0422, "lon": 72.8553, "zone": "Mithi River", "risk_base": 85},
    "Kurla":     {"lat": 19.0726, "lon": 72.8795, "zone": "Mithi River", "risk_base": 80},
    "Sion":      {"lat": 19.0398, "lon": 72.8614, "zone": "Mithi River", "risk_base": 78},
    "Andheri":   {"lat": 19.1197, "lon": 72.8468, "zone": "Suburban West", "risk_base": 60},
    "Juhu":      {"lat": 19.1075, "lon": 72.8263, "zone": "Coastal", "risk_base": 72},
    "Bandra":    {"lat": 19.0596, "lon": 72.8295, "zone": "Coastal", "risk_base": 65},
    "Worli":     {"lat": 19.0176, "lon": 72.8178, "zone": "Coastal", "risk_base": 58},
    "Colaba":    {"lat": 18.9067, "lon": 72.8147, "zone": "Coastal South", "risk_base": 50},
}

# Demo BMC pump/drainage stations (realistic Mumbai locations)
BMC_STATIONS: list[dict] = [
    {"id": "PS-01", "name": "Dharavi Pumping Station",  "lat": 19.0410, "lon": 72.8540, "capacity_pct": 72,  "status": "OPERATIONAL"},
    {"id": "PS-02", "name": "Mithi River Gate A",       "lat": 19.0680, "lon": 72.8710, "capacity_pct": 55,  "status": "DEGRADED"},
    {"id": "PS-03", "name": "Kurla Drainage Unit",      "lat": 19.0750, "lon": 72.8820, "capacity_pct": 90,  "status": "OPERATIONAL"},
    {"id": "PS-04", "name": "Andheri West Station",     "lat": 19.1210, "lon": 72.8390, "capacity_pct": 88,  "status": "OPERATIONAL"},
    {"id": "PS-05", "name": "Juhu Coastal Pump",        "lat": 19.1080, "lon": 72.8250, "capacity_pct": 40,  "status": "DEGRADED"},
    {"id": "PS-06", "name": "Bandra Outfall Gate",      "lat": 19.0540, "lon": 72.8210, "capacity_pct": 95,  "status": "OPERATIONAL"},
]

NEIGHBORHOOD_STATION: dict[str, str] = {
    "Dharavi": "PS-01", "Kurla": "PS-03", "Sion": "PS-01",
    "Andheri": "PS-04", "Juhu": "PS-05", "Bandra": "PS-06",
    "Worli": "PS-06",   "Colaba": "PS-06",
}

# ── Simulation presets ────────────────────────────────────────────────────────
PRESETS: dict[str, dict] = {
    "routine": {
        "label": "🌧️ Routine Heavy Monsoon",
        "color": "#10b981",
        "rainfall_mm_hr": 18, "duration_hr": 2,
        "mithi_level_m": 1.8, "surge_m": 0.3,
        "drainage_pct": 85,
        "description": "18 mm/hr for 2 hours. BMC stations operational. System manages with minor ponding in low-lying areas.",
    },
    "monsoon2017": {
        "label": "⛈️ August 2017 Monsoon",
        "color": "#f59e0b",
        "rainfall_mm_hr": 25, "duration_hr": 6,
        "mithi_level_m": 3.1, "surge_m": 0.8,
        "drainage_pct": 60,
        "description": "298 mm in 12 hrs. Mithi River elevated. Sion, Kurla, Dharavi submerged. Rail network halted for 18 hours.",
    },
    "blacktuesday": {
        "label": "🔴 Black Tuesday — Jul 26, 2005",
        "color": "#ef4444",
        "rainfall_mm_hr": 39, "duration_hr": 12,
        "mithi_level_m": 4.8, "surge_m": 1.4,
        "drainage_pct": 25,
        "description": "944 mm in 24 hrs — highest single-day rainfall ever recorded in Mumbai. Mithi River breached. ~1,000 lives lost. City paralysed for 3 days.",
    },
    "cyclone": {
        "label": "🌀 Severe Cyclone Approach",
        "color": "#a855f7",
        "rainfall_mm_hr": 55, "duration_hr": 10,
        "mithi_level_m": 5.5, "surge_m": 2.8,
        "drainage_pct": 10,
        "description": "Hypothetical severe cyclonic storm. Extreme Arabian Sea surge blocks all coastal outfalls. Mithi at critical level. Near-total drainage failure.",
    },
}

# Notable historic flood events
HISTORIC_EVENTS = [
    {"date": "26 Jul 2005", "name": "Black Tuesday", "rain_mm": 944, "note": "944 mm in 24 h — highest single-day rainfall ever recorded in Mumbai. ~1,000 lives lost."},
    {"date": "29 Aug 2017", "name": "2017 Monsoon",  "rain_mm": 298, "note": "298 mm in 12 h. Sion, Kurla, Dharavi submerged. Rail network halted for 18 hours."},
    {"date": "16 Jul 2020", "name": "Malad Floods",  "rain_mm": 230, "note": "230 mm overnight. Taloja MIDC wall collapse. Mithi River breached banks at Sion."},
    {"date": "19 Sep 2024", "name": "Sept 2024",     "rain_mm": 180, "note": "180 mm in 6 h. Andheri subway flooded. Coastal roads inundated at high tide."},
]

# ── Data fetchers ──────────────────────────────────────────────────────────────

@st.cache_data(ttl=600, show_spinner=False)
def get_open_meteo() -> dict:
    """Fetch current conditions + 12-hour forecast from Open-Meteo (no API key)."""
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": MUMBAI_LAT,
                "longitude": MUMBAI_LON,
                "current": "precipitation,rain,wind_speed_10m,wind_direction_10m,weather_code",
                "hourly": "precipitation_probability,precipitation,wind_speed_10m",
                "timezone": "Asia/Kolkata",
                "forecast_days": 1,
            },
            headers=_HEADERS,
            timeout=12,
        )
        if r.ok:
            return r.json()
    except Exception:
        pass
    return {}



@st.cache_data(ttl=86400, show_spinner=False)
def get_osm_streets(neighborhood: str) -> list[dict]:
    """Fetch OSM street geometry for a Mumbai neighbourhood via Overpass."""
    info = NEIGHBORHOODS.get(neighborhood, {})
    if not info:
        return []
    lat, lon = info["lat"], info["lon"]
    delta = 0.018
    bbox = f"{lat-delta},{lon-delta},{lat+delta},{lon+delta}"
    query = f"""
    [out:json][timeout:60];
    (
      way["highway"~"trunk|primary|secondary|tertiary|residential|unclassified|service|living_street|road"]["name"]({bbox});
    );
    out body geom qt;
    """
    try:
        r = requests.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": query},
            headers=_HEADERS,
            timeout=70,
        )
        if not r.ok:
            return []
        elements = r.json().get("elements", [])
        streets = []
        for el in elements:
            geom = el.get("geometry", [])
            if len(geom) < 2:
                continue
            tags = el.get("tags", {})
            coords = [[g["lat"], g["lon"]] for g in geom]
            mid_idx = len(coords) // 2
            streets.append({
                "name": tags.get("name") or tags.get("name:en") or "Unnamed road",
                "highway": tags.get("highway", "unclassified"),
                "coords": coords,
                "mid_lat": coords[mid_idx][0],
                "mid_lon": coords[mid_idx][1],
            })
        return streets
    except Exception:
        return []


# ── Scoring helpers ────────────────────────────────────────────────────────────


def _depth_color(depth_in: float) -> str:
    """Smooth green → yellow → red → dark red gradient proportional to flood depth."""
    stops = [
        (0.0,  (16,  185, 129)),  # green
        (1.0,  (250, 204,  21)),  # yellow
        (6.0,  (239,  68,  68)),  # red
        (12.0, (127,  29,  29)),  # dark red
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
    """Returns (flood_status, label, color) for a given depth in inches."""
    color = _depth_color(depth_in)
    if depth_in >= 12:
        return "SEVERE",   f"~{depth_in:.1f} in — severe flooding",         color
    if depth_in >= 6:
        return "MAJOR",    f"~{depth_in:.1f} in — Turn Around Don't Drown", color
    if depth_in >= 1:
        return "FLOODING", f"~{depth_in:.1f} in — use extreme caution",     color
    if depth_in >= 0.3:
        return "WET",      f"~{depth_in:.1f} in — minor standing water",    color
    return "CLEAR",        "Passable",                                        color


def _passability(depth_in: float) -> str:
    if depth_in >= 6:  return "🔴 Turn Around Don't Drown"
    if depth_in >= 1:  return "🟠 Use extreme caution"
    if depth_in >= 0.3: return "🟡 Minor standing water"
    return "🟢 Passable"


# Road type vulnerability — residential lanes and unclassified roads flood first
_ROAD_VULNERABILITY: dict[str, float] = {
    "trunk":         0.10,
    "trunk_link":    0.12,
    "primary":       0.15,
    "primary_link":  0.18,
    "secondary":     0.30,
    "secondary_link":0.33,
    "tertiary":      0.50,
    "tertiary_link": 0.52,
    "residential":   0.75,
    "unclassified":  0.80,
    "service":       0.70,
    "living_street": 0.90,
    "road":          0.65,
}


def _street_vulnerability(street: dict) -> float:
    """
    Deterministic vulnerability score 0–1 for a street.
    Combines road type hierarchy + stable per-street variation from name hash.
    """
    base = _ROAD_VULNERABILITY.get(street.get("highway", "unclassified"), 0.65)
    # Stable pseudo-random spread from street name so it looks natural on re-render
    name_hash = sum(ord(c) for c in street.get("name", "x")) % 100 / 100.0
    variation  = (name_hash - 0.5) * 0.35   # ±0.175 spread around the base
    return max(0.05, min(0.98, base + variation))


def score_streets(
    streets: list[dict],
    precip_mm_hr: float,
    station: dict | None,
) -> list[dict]:
    """Score each street by vulnerability rank and current rainfall intensity."""
    if not streets:
        return []

    capacity = 12.0
    excess_mm = max(0.0, precip_mm_hr - capacity)
    base_in = min(excess_mm / 25.4 * 1.8, 15.0)

    if station:
        op = station.get("capacity_pct", 100) / 100
        if station.get("status") == "DEGRADED":
            base_in *= (1.0 + (1.0 - op) * 0.6)

    scored = []
    for s in streets:
        vuln     = _street_vulnerability(s)
        depth_in = round(base_in * vuln, 2)
        status, label, color = _depth_label(depth_in)
        scored.append({
            **s,
            "depth_in":     depth_in,
            "flood_status": status,
            "depth_label":  label,
            "passability":  _passability(depth_in),
            "color":        color,
        })

    scored.sort(key=lambda x: x["depth_in"], reverse=True)
    return scored


# ── Simulation engine ─────────────────────────────────────────────────────────

def _mithi_factor(mithi_level_m: float) -> float:
    """Higher Mithi River level reduces drainage outfall capacity."""
    if mithi_level_m >= 5.0: return 0.40
    if mithi_level_m >= 4.0: return 0.58  # danger threshold
    if mithi_level_m >= 3.0: return 0.75
    if mithi_level_m >= 2.0: return 0.90
    return 1.00


def _surge_factor(surge_m: float) -> float:
    """Arabian Sea surge blocks coastal outfall gates."""
    if surge_m >= 2.5: return 0.45
    if surge_m >= 1.5: return 0.62
    if surge_m >= 0.8: return 0.80
    return 1.00


def _cyclone_category(wind_kmh: float) -> tuple[str, str]:
    if wind_kmh >= 220: return "Extremely Severe Cyclonic Storm", "#a855f7"
    if wind_kmh >= 167: return "Very Severe Cyclonic Storm",      "#ef4444"
    if wind_kmh >= 118: return "Severe Cyclonic Storm",           "#f97316"
    if wind_kmh >= 89:  return "Cyclonic Storm",                  "#f59e0b"
    if wind_kmh >= 63:  return "Deep Depression",                 "#3b82f6"
    return                     "Below Cyclone Threshold",          "#10b981"


def _project_depth(
    rainfall_mm_hr: float,
    duration_hr: float,
    mithi_level_m: float,
    surge_m: float,
    drainage_pct: float,
) -> float:
    """Project standing water depth (inches) for a given storm scenario."""
    capacity_mm_hr = 15.0 * (drainage_pct / 100)  # city-wide average adjusted by BMC capacity
    mf = _mithi_factor(mithi_level_m)
    sf = _surge_factor(surge_m)
    effective_capacity = capacity_mm_hr * mf * sf
    excess_mm_hr = max(0.0, rainfall_mm_hr - effective_capacity)
    # Accumulation over duration, with partial drainage recovery after peak
    total_excess_mm = excess_mm_hr * min(duration_hr, 6) + (excess_mm_hr * 0.4 * max(0, duration_hr - 6))
    depth_in = total_excess_mm / 25.4
    return round(min(depth_in, 30.0), 2)


def _sim_score_streets(
    streets: list[dict],
    base_depth_in: float,
    station: dict | None,
) -> list[dict]:
    """Score streets using a simulator-projected base depth + vulnerability ranking."""
    if not streets:
        return []

    adjusted = base_depth_in
    if station and station.get("status") == "DEGRADED":
        op = station.get("capacity_pct", 100) / 100
        adjusted *= (1.0 + (1.0 - op) * 0.5)

    scored = []
    for s in streets:
        vuln     = _street_vulnerability(s)
        depth_in = round(adjusted * vuln, 2)
        status, label, color = _depth_label(depth_in)
        scored.append({
            **s,
            "depth_in":     depth_in,
            "flood_status": status,
            "depth_label":  label,
            "passability":  _passability(depth_in),
            "color":        color,
        })

    scored.sort(key=lambda x: x["depth_in"], reverse=True)
    return scored


def _build_timeline(rainfall_mm_hr: float, duration_hr: float,
                    mithi_level_m: float, surge_m: float, drainage_pct: float) -> list[dict]:
    """Hour-by-hour projected standing water depth (inches)."""
    rows = []
    capacity = 15.0 * (drainage_pct / 100) * _mithi_factor(mithi_level_m) * _surge_factor(surge_m)
    excess = max(0.0, rainfall_mm_hr - capacity)
    accumulated = 0.0
    for hr in range(int(duration_hr) + 4):
        if hr < duration_hr:
            accumulated += excess / 25.4
        else:
            # Post-storm drainage at ~30% of capacity
            drain_rate = capacity * 0.30 / 25.4
            accumulated = max(0.0, accumulated - drain_rate)
        rows.append({"hour": hr, "depth_in": round(min(accumulated, 30.0), 2)})
    return rows


# ── Extract weather values ─────────────────────────────────────────────────────

def _parse_weather(raw: dict) -> dict:
    cur = raw.get("current", {})
    hourly = raw.get("hourly", {})
    precip_now  = float(cur.get("precipitation", 0) or 0)
    wind_now    = float(cur.get("wind_speed_10m", 0) or 0)
    weather_code = int(cur.get("weather_code", 0) or 0)

    times  = hourly.get("time", [])[:12]
    probs  = hourly.get("precipitation_probability", [])[:12]
    precips = hourly.get("precipitation", [])[:12]

    # Determine monsoon season (June–September IST)
    month = datetime.now(timezone.utc).month
    monsoon_active = 6 <= month <= 9

    return {
        "precip_now_mm":   precip_now,
        "wind_kmh":        wind_now,
        "weather_code":    weather_code,
        "monsoon_active":  monsoon_active,
        "hours":           times,
        "precip_probs":    [p or 0 for p in probs],
        "precip_amounts":  [p or 0 for p in precips],
        "max_prob":        max((p or 0 for p in probs), default=0),
        "total_12h_mm":    sum((p or 0 for p in precips)),
    }


def _weather_description(code: int) -> str:
    if code == 0:   return "Clear sky"
    if code <= 3:   return "Partly cloudy"
    if code <= 49:  return "Foggy"
    if code <= 67:  return "Rain"
    if code <= 77:  return "Snow/sleet"
    if code <= 82:  return "Rain showers"
    if code <= 99:  return "Thunderstorm"
    return "Unknown"


# ── Main app ───────────────────────────────────────────────────────────────────

st.title("🌊 WaterLine Mumbai")
st.caption("Real-time flood risk intelligence for Mumbai · Open-Meteo · OpenStreetMap")

# Fetch weather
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
        "<span style='color:#475569;font-size:0.72rem;'>2 of 8</span>"
        "</a>",
        unsafe_allow_html=True,
    )
    st.markdown("### WaterLine Mumbai")
    st.caption("Brihanmumbai Municipal Corporation · Flood Resilience")

    neighborhood = st.selectbox("Neighbourhood", list(NEIGHBORHOODS.keys()), index=0)
    nbhd_info    = NEIGHBORHOODS[neighborhood]
    station_id   = NEIGHBORHOOD_STATION.get(neighborhood)
    station      = next((s for s in BMC_STATIONS if s["id"] == station_id), None)

    st.divider()
    st.markdown("**Current Conditions**")

    precip_now = wx["precip_now_mm"]
    wind_now   = wx["wind_kmh"]

    if wx["monsoon_active"]:
        st.warning("🌧️ Active monsoon season")
    else:
        st.info("☀️ Dry season")

    st.metric("Rainfall (now)", f"{precip_now:.1f} mm/hr")
    st.metric("Wind Speed",     f"{wind_now:.0f} km/h")
    st.metric("12h Precip",     f"{wx['total_12h_mm']:.1f} mm")
    st.metric("Peak Rain Prob", f"{wx['max_prob']:.0f}%")

    st.divider()
    st.markdown("**Mithi River Status** *(demo)*")
    mithi_level = 3.2 if wx["precip_now_mm"] > 5 else 1.4
    mithi_color = "#ef4444" if mithi_level > 2.5 else "#f59e0b" if mithi_level > 1.8 else "#10b981"
    st.markdown(
        f"<div style='background:#1e293b;border-left:3px solid {mithi_color};"
        f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.85rem;'>"
        f"<b style='color:{mithi_color};'>{'⚠️ ELEVATED' if mithi_level > 2.5 else 'NORMAL'}</b><br>"
        f"Water level: <b>{mithi_level:.1f} m</b> (danger: 4.0 m)<br>"
        f"Trend: {'↑ Rising' if wx['precip_now_mm'] > 3 else '→ Stable'}"
        f"</div>",
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown("**BMC Drainage Station**")
    if station:
        sc = "#10b981" if station["status"] == "OPERATIONAL" else "#f59e0b"
        st.markdown(
            f"<div style='background:#1e293b;border-left:3px solid {sc};"
            f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.82rem;'>"
            f"<b style='color:#f1f5f9;'>{station['name']}</b><br>"
            f"<span style='color:{sc};font-weight:700;'>{station['status']}</span><br>"
            f"Capacity: <b>{station['capacity_pct']}%</b>"
            f"</div>",
            unsafe_allow_html=True,
        )

    st.divider()
    st.caption("Data: Open-Meteo · OSM · BMC (demo)")
    st.caption("WaterLine Global · Tulane Freeman School")

# ── Main content ───────────────────────────────────────────────────────────────
tab_map, tab_dash, tab_sim = st.tabs(["🗺️ Risk Map", "📊 Dashboard", "⛈️ Simulator"])

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — RISK MAP
# ═══════════════════════════════════════════════════════════════════════════════
with tab_map:
    col_map, col_list = st.columns([3, 1])

    with col_map:
        with st.spinner(f"Loading streets for {neighborhood}…"):
            streets = get_osm_streets(neighborhood)

        scored = score_streets(streets, precip_now, station)

        # Build Folium map
        m = folium.Map(
            location=[nbhd_info["lat"], nbhd_info["lon"]],
            zoom_start=15,
            tiles="CartoDB positron",
        )

        # Draw streets
        for s in scored:
            weight = 7 if s["depth_in"] >= 6 else 5 if s["depth_in"] >= 1 else 4
            popup_html = f"""
            <div style='font-family:sans-serif;font-size:13px;color:#0f172a;min-width:200px;'>
              <b style='font-size:14px;'>{s['name']}</b><br>
              <span style='color:#64748b;'>{s['highway'].replace('_',' ').title()}</span><br><br>
              <b>Flood depth:</b> {s['depth_label']}<br>
              <b>Passability:</b> {s['passability']}
            </div>
            """
            folium.PolyLine(
                s["coords"],
                color=s["color"],
                weight=weight,
                opacity=0.85,
                popup=folium.Popup(popup_html, max_width=260),
                tooltip=f"{s['name']} — {s['depth_label']}",
            ).add_to(m)

        # BMC pump stations
        for ps in BMC_STATIONS:
            sc = "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            folium.CircleMarker(
                location=[ps["lat"], ps["lon"]],
                radius=8,
                color=sc,
                fill=True,
                fill_color=sc,
                fill_opacity=0.9,
                popup=folium.Popup(
                    f"<div style='color:#0f172a;font-size:12px;'>"
                    f"<b>{ps['name']}</b><br>"
                    f"Status: <b style='color:{sc};'>{ps['status']}</b><br>"
                    f"Capacity: {ps['capacity_pct']}%</div>",
                    max_width=200,
                ),
                tooltip=f"💧 {ps['name']}",
            ).add_to(m)

        # Neighbourhood marker
        folium.Marker(
            location=[nbhd_info["lat"], nbhd_info["lon"]],
            popup=f"<b>{neighborhood}</b><br>Zone: {nbhd_info['zone']}",
            tooltip=neighborhood,
            icon=folium.Icon(color="blue", icon="info-sign"),
        ).add_to(m)

        # Legend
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
          <span style='color:#10b981;'>●</span> BMC Station — OK &nbsp;
          <span style='color:#f59e0b;'>●</span> Degraded
        </div>
        """
        m.get_root().html.add_child(folium.Element(legend_html))

        st_folium(m, width=None, height=540, returned_objects=[])

    with col_list:
        st.markdown(f"**Streets in {neighborhood}**")
        st.caption(f"{len(scored)} segments loaded")

        if scored:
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
                    f"</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.warning("Street data unavailable — OSM may be unreachable.")

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
with tab_dash:

    # ── Metrics row ────────────────────────────────────────────────────────────
    m1, m2, m3, m4, m5 = st.columns(5)

    # Overall risk level
    risk_score = nbhd_info["risk_base"]
    if precip_now > 25:  risk_score = min(100, risk_score + 15)
    elif precip_now > 10: risk_score = min(100, risk_score + 8)
    if wx["monsoon_active"]: risk_score = min(100, risk_score + 5)
    if station and station["status"] == "DEGRADED": risk_score = min(100, risk_score + 10)

    if risk_score >= 75:   risk_label, risk_color = "CRITICAL", "#a855f7"
    elif risk_score >= 50: risk_label, risk_color = "HIGH",     "#ef4444"
    elif risk_score >= 25: risk_label, risk_color = "MODERATE", "#f59e0b"
    else:                  risk_label, risk_color = "LOW",       "#10b981"

    m1.metric("Flood Risk",       risk_label)
    m2.metric("Rain Now",         f"{precip_now:.1f} mm/hr")
    m3.metric("Wind",             f"{wind_now:.0f} km/h")
    m4.metric("12h Total",        f"{wx['total_12h_mm']:.1f} mm")
    m5.metric("Conditions",       _weather_description(wx["weather_code"]))

    st.divider()

    # ── 12-hour forecast strip ─────────────────────────────────────────────────
    st.subheader("12-Hour Precipitation Forecast")
    if wx["hours"]:
        hour_labels = []
        for h in wx["hours"]:
            try:
                dt = datetime.fromisoformat(h)
                hour_labels.append(dt.strftime("%H:%M"))
            except Exception:
                hour_labels.append(h[-5:])

        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=hour_labels,
            y=wx["precip_probs"],
            name="Rain probability (%)",
            marker_color=[
                "#ef4444" if p >= 70 else "#f59e0b" if p >= 40 else "#0ea5e9"
                for p in wx["precip_probs"]
            ],
            text=[f"{p}%" for p in wx["precip_probs"]],
            textposition="outside",
            hovertemplate="%{x} — %{y}% chance of rain<extra></extra>",
        ))
        fig.add_trace(go.Scatter(
            x=hour_labels,
            y=wx["precip_amounts"],
            name="Precip (mm)",
            yaxis="y2",
            mode="lines+markers",
            line=dict(color="#7c3aed", width=2),
            hovertemplate="%{x} — %{y:.1f} mm<extra></extra>",
        ))
        fig.add_hline(y=70, line_dash="dash", line_color="#ef4444",
                      annotation_text="High risk", annotation_position="right")
        fig.update_layout(
            paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc",
            font_color="#0f172a", height=240,
            margin=dict(l=10, r=80, t=10, b=20),
            yaxis=dict(title="Precip probability (%)", range=[0, 120]),
            yaxis2=dict(title="mm", overlaying="y", side="right"),
            legend=dict(orientation="h", x=0, y=1.1),
            showlegend=True,
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.warning("Forecast unavailable — check Open-Meteo connection.")

    st.divider()

    # ── Two columns: station status + flood context ────────────────────────────
    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("BMC Drainage Stations")
        for ps in BMC_STATIONS:
            sc = "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            bar_w = ps["capacity_pct"]
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-top:3px solid {sc};border-radius:8px;padding:10px 12px;"
                f"margin-bottom:8px;font-size:0.82rem;'>"
                f"<b style='color:#f1f5f9;'>{ps['name']}</b> "
                f"<span style='color:{sc};font-weight:700;'>{ps['status']}</span><br>"
                f"<div style='background:#334155;border-radius:4px;height:6px;margin:6px 0;'>"
                f"<div style='background:{sc};width:{bar_w}%;height:6px;border-radius:4px;'></div></div>"
                f"<span style='color:#94a3b8;'>Capacity: {bar_w}%</span>"
                f"</div>",
                unsafe_allow_html=True,
            )

    with col_b:
        st.subheader("Mumbai Flood Context")

        # Monsoon context card
        month_name = datetime.now().strftime("%B")
        if wx["monsoon_active"]:
            st.markdown(
                f"<div style='background:#1e293b;border-left:4px solid #ef4444;"
                f"border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
                f"<b style='color:#ef4444;'>🌧️ Monsoon Active — {month_name}</b><br>"
                f"<span style='color:#cbd5e1;font-size:0.85rem;'>"
                f"Mumbai receives ~2,400 mm annually, 90% falling June–September. "
                f"Drainage capacity: ~25 mm/hr (modern areas), ~10 mm/hr (older zones)."
                f"</span></div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"<div style='background:#1e293b;border-left:4px solid #10b981;"
                f"border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
                f"<b style='color:#10b981;'>☀️ Dry Season — {month_name}</b><br>"
                f"<span style='color:#cbd5e1;font-size:0.85rem;'>"
                f"Low flood risk outside monsoon. Arabian Sea tidal surge remains a minor factor."
                f"</span></div>",
                unsafe_allow_html=True,
            )

        st.markdown("**Notable Flood Events**")
        for ev in HISTORIC_EVENTS:
            intensity = min(int(ev["rain_mm"] / 944 * 100), 100)
            bar_color = "#ef4444" if intensity > 60 else "#f59e0b" if intensity > 30 else "#0ea5e9"
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-radius:8px;padding:8px 12px;margin-bottom:6px;font-size:0.8rem;'>"
                f"<b style='color:#f1f5f9;'>{ev['name']}</b> "
                f"<span style='color:#64748b;'>{ev['date']}</span> "
                f"<span style='color:{bar_color};font-weight:700;'>{ev['rain_mm']} mm</span><br>"
                f"<span style='color:#94a3b8;'>{ev['note']}</span>"
                f"</div>",
                unsafe_allow_html=True,
            )

    st.divider()

    # ── Platform note ──────────────────────────────────────────────────────────
    st.markdown(
        "<div style='background:#f1f5f9;border:1px solid #e2e8f0;border-radius:8px;"
        "padding:12px 16px;font-size:0.82rem;color:#374151;'>"
        "<b>🌍 WaterLine Global Platform</b> — This Mumbai deployment uses the same "
        "open-data stack as WaterLine NOLA: OpenStreetMap streets and "
        "real-time weather APIs. BMC drainage station data shown here is representative demo "
        "data. A full deployment would integrate live BMC SCADA feeds and IMD rainfall telemetry."
        "</div>",
        unsafe_allow_html=True,
    )

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — SIMULATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Mumbai Storm Simulator")
    st.caption("Project flood conditions across Mumbai's drainage network using historical event parameters.")

    # ── Preset buttons ─────────────────────────────────────────────────────────
    st.markdown("**Load a historical scenario:**")
    preset_cols = st.columns(4)
    preset_keys = list(PRESETS.keys())
    selected_preset = st.session_state.get("mbai_preset", None)

    for i, key in enumerate(preset_keys):
        p = PRESETS[key]
        if preset_cols[i].button(p["label"], key=f"mbai_preset_{key}", use_container_width=True):
            st.session_state["mbai_preset"] = key
            st.rerun()

    if selected_preset and selected_preset in PRESETS:
        pdata = PRESETS[selected_preset]
        pcolor = pdata["color"]
        st.markdown(
            f"<div style='background:#1e293b;border-left:4px solid {pcolor};"
            f"border-radius:0 8px 8px 0;padding:10px 14px;margin:8px 0;'>"
            f"<b style='color:{pcolor};'>{pdata['label']}</b><br>"
            f"<span style='color:#cbd5e1;font-size:0.85rem;'>{pdata['description']}</span>"
            f"</div>",
            unsafe_allow_html=True,
        )
        _defaults = pdata
    else:
        _defaults = PRESETS["routine"]

    st.divider()

    # ── Simulation controls ────────────────────────────────────────────────────
    sc1, sc2 = st.columns(2)

    with sc1:
        sim_rainfall = st.slider(
            "Rainfall Intensity (mm/hr)", 0, 100,
            int(_defaults["rainfall_mm_hr"]),
            help="Mumbai's 2005 Black Tuesday peaked at ~39 mm/hr sustained.",
        )
        sim_mithi = st.slider(
            "Mithi River Level (m)", 0.0, 6.0,
            float(_defaults["mithi_level_m"]), step=0.1,
            help="Danger threshold: 4.0 m. At 5.0+ m the river backs up into Dharavi and Kurla.",
        )
        sim_drainage = st.slider(
            "BMC Drainage Capacity (%)", 0, 100,
            int(_defaults["drainage_pct"]),
            help="100% = all stations fully operational. Drops during monsoon fatigue and power outages.",
        )

    with sc2:
        sim_duration = st.slider(
            "Storm Duration (hours)", 1, 18,
            int(_defaults["duration_hr"]),
        )
        sim_surge = st.slider(
            "Arabian Sea Surge (m)", 0.0, 3.5,
            float(_defaults["surge_m"]), step=0.1,
            help="Surge above 1.5 m blocks coastal outfall gates (Juhu, Bandra, Worli).",
        )

    # ── Run simulation ─────────────────────────────────────────────────────────
    sim_base_depth = _project_depth(
        sim_rainfall, sim_duration, sim_mithi, sim_surge, sim_drainage
    )
    mf = _mithi_factor(sim_mithi)
    sf = _surge_factor(sim_surge)

    # Wind speed derived from surge (proxy for cyclone intensity)
    sim_wind_kmh = sim_surge * 60 + sim_rainfall * 1.2
    wind_label, wind_color = _cyclone_category(sim_wind_kmh)

    st.divider()

    # ── Summary metrics ────────────────────────────────────────────────────────
    sm1, sm2, sm3, sm4, sm5 = st.columns(5)
    sm1.metric("Peak Depth (lowest streets)", f"{sim_base_depth:.1f} in")
    sm2.metric("Rainfall",                    f"{sim_rainfall} mm/hr")
    sm3.metric("Mithi River",                 f"{sim_mithi:.1f} m",
               delta="⚠️ DANGER" if sim_mithi >= 4.0 else "Normal",
               delta_color="inverse" if sim_mithi >= 4.0 else "normal")
    sm4.metric("Sea Surge",                   f"{sim_surge:.1f} m")
    sm5.metric("Drainage",                    f"{sim_drainage}%")

    # Wind / cyclone alert
    if sim_wind_kmh >= 63:
        st.markdown(
            f"<div style='background:#1e293b;border-left:4px solid {wind_color};"
            f"border-radius:0 8px 8px 0;padding:8px 14px;margin:6px 0;'>"
            f"<b style='color:{wind_color};'>🌀 {wind_label}</b> "
            f"<span style='color:#cbd5e1;font-size:0.85rem;'>"
            f"Estimated wind equivalent: {sim_wind_kmh:.0f} km/h · "
            f"Arabian Sea outfall gates: {'BLOCKED' if sim_surge >= 1.5 else 'Open'} · "
            f"Mithi backpressure: {round((1-mf)*100):.0f}% drainage reduction"
            f"</span></div>",
            unsafe_allow_html=True,
        )

    # Mithi danger alert
    if sim_mithi >= 4.0:
        st.error(
            f"⚠️ Mithi River at {sim_mithi:.1f} m — above danger threshold (4.0 m). "
            f"Dharavi, Kurla, and Sion drainage severely impaired. Expect inland backflow."
        )

    st.divider()

    # ── Sim map + street list ──────────────────────────────────────────────────
    smap_col, slist_col = st.columns([3, 1])

    with smap_col:
        st.markdown(f"**Projected street flooding — {neighborhood}**")
        with st.spinner("Computing street flood depths…"):
            sim_streets = get_osm_streets(neighborhood)

        sim_scored = _sim_score_streets(sim_streets, sim_base_depth, station)

        sim_map = folium.Map(
            location=[nbhd_info["lat"], nbhd_info["lon"]],
            zoom_start=15,
            tiles="CartoDB positron",
        )

        for s in sim_scored:
            weight = 8 if s["depth_in"] >= 6 else 6 if s["depth_in"] >= 1 else 4
            folium.PolyLine(
                s["coords"],
                color=s["color"],
                weight=weight,
                opacity=0.9,
                tooltip=f"{s['name']} — {s['depth_label']}",
                popup=folium.Popup(
                    f"<div style='font-size:13px;color:#0f172a;min-width:190px;'>"
                    f"<b>{s['name']}</b><br>"
                    f"<span style='color:#64748b;'>{s['highway'].replace('_',' ').title()}</span><br><br>"
                    f"<b>Sim depth:</b> {s['depth_label']}<br>"
                    f"<b>Passability:</b> {s['passability']}"
                    f"</div>",
                    max_width=240,
                ),
            ).add_to(sim_map)

        # BMC stations on sim map
        for ps in BMC_STATIONS:
            sc_color = "#f59e0b" if sim_drainage < 50 else "#10b981" if ps["status"] == "OPERATIONAL" else "#f59e0b"
            folium.CircleMarker(
                location=[ps["lat"], ps["lon"]],
                radius=8, color=sc_color, fill=True,
                fill_color=sc_color, fill_opacity=0.9,
                tooltip=f"💧 {ps['name']} — {round(ps['capacity_pct'] * sim_drainage / 100)}% sim capacity",
            ).add_to(sim_map)

        sim_legend = """
        <div style='position:fixed;bottom:30px;left:30px;z-index:9999;
                    background:white;border:1px solid #e2e8f0;border-radius:8px;
                    padding:10px 14px;font-size:12px;color:#0f172a;box-shadow:0 2px 8px rgba(0,0,0,0.1);'>
          <b>Simulated Flood Depth</b><br>
          <div style='margin:5px 0;height:12px;width:150px;border-radius:4px;
                      background:linear-gradient(to right,#10b981,#face15,#ef4444,#7f1d1d);'></div>
          <div style='display:flex;justify-content:space-between;width:150px;font-size:10px;color:#64748b;'>
            <span>Dry</span><span>1 in</span><span>6 in</span><span>12+ in</span>
          </div>
        </div>
        """
        sim_map.get_root().html.add_child(folium.Element(sim_legend))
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
                f"</div>",
                unsafe_allow_html=True,
            )

    st.divider()

    # ── Hour-by-hour timeline ──────────────────────────────────────────────────
    st.subheader("Projected Flood Timeline")
    timeline = _build_timeline(sim_rainfall, sim_duration, sim_mithi, sim_surge, sim_drainage)
    df_tl = pd.DataFrame(timeline)

    fig_tl = go.Figure()
    fig_tl.add_trace(go.Scatter(
        x=df_tl["hour"], y=df_tl["depth_in"],
        mode="lines+markers",
        fill="tozeroy",
        fillcolor="rgba(14,165,233,0.15)",
        line=dict(color="#0ea5e9", width=2.5),
        name="Standing water (in)",
        hovertemplate="Hour %{x} — %{y:.1f} in<extra></extra>",
    ))
    fig_tl.add_hline(y=1,  line_dash="dot", line_color="#f59e0b",
                     annotation_text='Ankle deep (1")',  annotation_position="right")
    fig_tl.add_hline(y=6,  line_dash="dot", line_color="#f97316",
                     annotation_text='Knee deep (6")',   annotation_position="right")
    fig_tl.add_hline(y=12, line_dash="dot", line_color="#ef4444",
                     annotation_text='Major flood (12")', annotation_position="right")
    fig_tl.add_vrect(
        x0=0, x1=sim_duration,
        fillcolor="rgba(239,68,68,0.07)", layer="below", line_width=0,
        annotation_text="Storm active", annotation_position="top left",
    )
    fig_tl.update_layout(
        paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc",
        font_color="#0f172a", height=380,
        margin=dict(l=20, r=130, t=30, b=20),
        xaxis_title="Hours into storm",
        yaxis_title="Standing water (inches)",
        showlegend=False,
    )
    st.plotly_chart(fig_tl, use_container_width=True)

    # ── Scenario comparison bar ────────────────────────────────────────────────
    st.subheader("Scenario Comparison")
    comp_rows = []
    for key, p in PRESETS.items():
        d = _project_depth(p["rainfall_mm_hr"], p["duration_hr"],
                           p["mithi_level_m"], p["surge_m"], p["drainage_pct"])
        comp_rows.append({"Scenario": p["label"].split(" ", 1)[1], "Peak depth (in)": d, "_color": p["color"]})

    # Add current custom settings if modified
    custom_depth = sim_base_depth
    comp_rows.append({"Scenario": "⚙️ Current Settings", "Peak depth (in)": custom_depth, "_color": "#0ea5e9"})

    fig_comp = go.Figure(go.Bar(
        x=[r["Scenario"] for r in comp_rows],
        y=[r["Peak depth (in)"] for r in comp_rows],
        marker_color=[r["_color"] for r in comp_rows],
        text=[f'{r["Peak depth (in)"]:.1f} in' for r in comp_rows],
        textposition="outside",
        hovertemplate="%{x}<br>Peak depth: %{y:.1f} in<extra></extra>",
    ))
    fig_comp.update_layout(
        paper_bgcolor="#ffffff", plot_bgcolor="#f8fafc",
        font_color="#0f172a", height=300,
        margin=dict(l=10, r=20, t=20, b=80),
        yaxis_title="Peak standing water (inches)",
        xaxis_tickangle=-20,
        showlegend=False,
    )
    st.plotly_chart(fig_comp, use_container_width=True)

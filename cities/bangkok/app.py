"""
WaterLine Bangkok — Flood Resilience Dashboard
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
    page_title="WaterLine Bangkok",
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
BANGKOK_LAT, BANGKOK_LON = 13.7563, 100.5018
_HEADERS = {"User-Agent": "WaterLineBangkok/1.0 (tulane.edu competition)"}

NEIGHBORHOODS: dict[str, dict] = {
    "Lat Phrao":      {"lat": 13.8182, "lon": 100.5697, "zone": "Northern Canal Belt",  "risk_base": 82},
    "Chatuchak":      {"lat": 13.8200, "lon": 100.5500, "zone": "Northern Canal Belt",  "risk_base": 75},
    "Dusit":          {"lat": 13.7757, "lon": 100.5080, "zone": "Chao Phraya Corridor", "risk_base": 70},
    "Phra Nakhon":    {"lat": 13.7563, "lon": 100.4930, "zone": "Chao Phraya Corridor", "risk_base": 68},
    "Bang Rak":       {"lat": 13.7262, "lon": 100.5131, "zone": "Central Business",     "risk_base": 55},
    "Sathon":         {"lat": 13.7215, "lon": 100.5277, "zone": "Central Business",     "risk_base": 52},
    "Khlong San":     {"lat": 13.7367, "lon": 100.4876, "zone": "Thonburi West Bank",   "risk_base": 78},
    "Prawet":         {"lat": 13.6776, "lon": 100.6060, "zone": "Eastern Lowlands",     "risk_base": 85},
    "Bang Na":        {"lat": 13.6667, "lon": 100.6000, "zone": "Eastern Lowlands",     "risk_base": 88},
    "Bang Khen":      {"lat": 13.8681, "lon": 100.5873, "zone": "Northern Suburbs",     "risk_base": 72},
}

# Bangkok Metropolitan Administration (BMA) drainage — demo data
BMA_STATIONS: list[dict] = [
    {"id": "BK-01", "name": "Chao Phraya Floodgate North",  "lat": 13.7750, "lon": 100.5010, "capacity_pct": 70,  "status": "OPERATIONAL"},
    {"id": "BK-02", "name": "Lat Phrao Canal Gate",         "lat": 13.8100, "lon": 100.5600, "capacity_pct": 55,  "status": "DEGRADED"},
    {"id": "BK-03", "name": "Khlong Saen Saep Pump",        "lat": 13.7530, "lon": 100.5800, "capacity_pct": 88,  "status": "OPERATIONAL"},
    {"id": "BK-04", "name": "Bang Na Drainage Station",     "lat": 13.6700, "lon": 100.6050, "capacity_pct": 45,  "status": "DEGRADED"},
    {"id": "BK-05", "name": "Thonburi Outfall Gate",        "lat": 13.7300, "lon": 100.4800, "capacity_pct": 92,  "status": "OPERATIONAL"},
    {"id": "BK-06", "name": "Prawet Floodgate",             "lat": 13.6800, "lon": 100.6100, "capacity_pct": 60,  "status": "OPERATIONAL"},
]

NEIGHBORHOOD_STATION: dict[str, str] = {
    "Lat Phrao": "BK-02", "Chatuchak": "BK-02", "Dusit": "BK-01",
    "Phra Nakhon": "BK-01", "Bang Rak": "BK-03", "Sathon": "BK-03",
    "Khlong San": "BK-05", "Prawet": "BK-06", "Bang Na": "BK-04",
    "Bang Khen": "BK-02",
}

HISTORIC_EVENTS = [
    {"date": "Oct–Dec 1983",      "rain_mm": 890,  "note": "890 mm above seasonal average. Chao Phraya crested 2.27 m. Much of Bangkok submerged for weeks."},
    {"date": "Nov 1995",          "rain_mm": 750,  "note": "Record Chao Phraya discharge. Eastern suburbs submerged for 3 weeks. $1B damage."},
    {"date": "Oct–Dec 2011",      "rain_mm": 1400, "note": "Worst floods in 50 years. 1/3 of Thailand submerged. 7 industrial estates inundated. $45B damage, 800 deaths."},
    {"date": "Sep–Oct 2021",      "rain_mm": 480,  "note": "480 mm above average. Northern suburbs and canal belt flooded. BMA emergency pumping activated."},
]

PRESETS: dict[str, dict] = {
    "routine": {
        "label": "🌧️ Routine Monsoon Rain",
        "color": "#10b981",
        "rainfall_mm_hr": 20, "duration_hr": 3,
        "chao_phraya_m": 1.2, "surge_m": 0.2, "drainage_pct": 85,
        "description": "20 mm/hr monsoon rain. Chao Phraya within normal range. Canal system manages with minor klong overflow.",
    },
    "monsoon2021": {
        "label": "⛈️ September 2021 Floods",
        "color": "#f59e0b",
        "rainfall_mm_hr": 35, "duration_hr": 8,
        "chao_phraya_m": 2.1, "surge_m": 0.6, "drainage_pct": 55,
        "description": "480 mm above seasonal average. Northern suburbs and Lat Phrao canal belt severely flooded. BMA emergency pumping activated.",
    },
    "floods2011": {
        "label": "🔴 Great Floods — Oct 2011",
        "color": "#ef4444",
        "rainfall_mm_hr": 55, "duration_hr": 16,
        "chao_phraya_m": 3.8, "surge_m": 1.2, "drainage_pct": 20,
        "description": "Worst floods in 50 years. 1/3 of Thailand submerged. Chao Phraya at 3.8 m above mean. 7 major industrial estates inundated. $45B damage.",
    },
    "catastrophic": {
        "label": "🌀 Typhoon Direct Strike",
        "color": "#a855f7",
        "rainfall_mm_hr": 80, "duration_hr": 20,
        "chao_phraya_m": 5.0, "surge_m": 2.5, "drainage_pct": 5,
        "description": "Hypothetical direct typhoon landfall. Gulf of Thailand surge overwhelms coastal defences. Chao Phraya catastrophically overtopped. Near-total city inundation.",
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
                "latitude": BANGKOK_LAT, "longitude": BANGKOK_LON,
                "current": "precipitation,rain,wind_speed_10m,weather_code",
                "hourly": "precipitation_probability,precipitation,wind_speed_10m",
                "timezone": "Asia/Bangkok", "forecast_days": 1,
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


# ── Weather parsing ────────────────────────────────────────────────────────────

def _parse_weather(raw: dict) -> dict:
    cur     = raw.get("current", {})
    hourly  = raw.get("hourly", {})
    month   = datetime.now(timezone.utc).month
    return {
        "precip_now_mm":  float(cur.get("precipitation", 0) or 0),
        "wind_kmh":       float(cur.get("wind_speed_10m", 0) or 0),
        "weather_code":   int(cur.get("weather_code", 0) or 0),
        "monsoon_active": 5 <= month <= 10,
        "hours":          hourly.get("time", [])[:12],
        "precip_probs":   [p or 0 for p in hourly.get("precipitation_probability", [])[:12]],
        "precip_amounts": [p or 0 for p in hourly.get("precipitation", [])[:12]],
        "max_prob":       max((p or 0 for p in hourly.get("precipitation_probability", [])[:12]), default=0),
        "total_12h_mm":   sum((p or 0 for p in hourly.get("precipitation", [])[:12])),
    }


def _weather_description(code: int) -> str:
    if code == 0:   return "Clear sky"
    if code <= 3:   return "Partly cloudy"
    if code <= 49:  return "Foggy / hazy"
    if code <= 67:  return "Rain"
    if code <= 82:  return "Rain showers"
    if code <= 99:  return "Thunderstorm"
    return "Unknown"


# ── Simulation engine ──────────────────────────────────────────────────────────

def _river_factor(chao_phraya_m: float) -> float:
    if chao_phraya_m >= 4.5: return 0.35
    if chao_phraya_m >= 3.5: return 0.50
    if chao_phraya_m >= 2.5: return 0.68  # danger threshold
    if chao_phraya_m >= 1.8: return 0.82
    return 1.00


def _surge_factor(surge_m: float) -> float:
    if surge_m >= 2.0: return 0.40
    if surge_m >= 1.2: return 0.60
    if surge_m >= 0.6: return 0.80
    return 1.00


def _project_depth(rainfall_mm_hr: float, duration_hr: float,
                   chao_phraya_m: float, surge_m: float, drainage_pct: float) -> float:
    capacity = 18.0 * (drainage_pct / 100)   # BMA design capacity ~18 mm/hr
    rf = _river_factor(chao_phraya_m)
    sf = _surge_factor(surge_m)
    effective = capacity * rf * sf
    excess    = max(0.0, rainfall_mm_hr - effective)
    total_mm  = excess * min(duration_hr, 8) + excess * 0.40 * max(0, duration_hr - 8)
    return round(min(total_mm / 25.4, 35.0), 2)


def _typhoon_category(wind_kmh: float) -> tuple[str, str]:
    if wind_kmh >= 220: return "Super Typhoon",          "#a855f7"
    if wind_kmh >= 185: return "Very Strong Typhoon",    "#ef4444"
    if wind_kmh >= 150: return "Strong Typhoon",         "#f97316"
    if wind_kmh >= 118: return "Typhoon",                "#f59e0b"
    if wind_kmh >= 63:  return "Tropical Storm",         "#3b82f6"
    return                     "Below Storm Threshold",   "#10b981"


def _build_timeline(rainfall_mm_hr: float, duration_hr: float,
                    chao_phraya_m: float, surge_m: float, drainage_pct: float) -> list[dict]:
    capacity = 18.0 * (drainage_pct / 100) * _river_factor(chao_phraya_m) * _surge_factor(surge_m)
    excess   = max(0.0, rainfall_mm_hr - capacity)
    accum    = 0.0
    rows     = []
    for hr in range(int(duration_hr) + 6):
        if hr < duration_hr:
            accum += excess / 25.4
        else:
            accum = max(0.0, accum - capacity * 0.20 / 25.4)
        rows.append({"hour": hr, "depth_in": round(min(accum, 35.0), 2)})
    return rows


def _base_in_from_rain(precip_mm_hr: float) -> float:
    capacity = 18.0
    excess   = max(0.0, precip_mm_hr - capacity)
    return round(min(excess / 25.4 * 1.5, 15.0), 2)


# ── Main app ───────────────────────────────────────────────────────────────────

st.title("🌊 WaterLine Bangkok")
st.caption("Real-time flood risk intelligence for Bangkok · Open-Meteo · OpenStreetMap · BMA")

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
        "<span style='color:#475569;font-size:0.72rem;'>4 of 8</span>"
        "</a>",
        unsafe_allow_html=True,
    )
    st.markdown("### WaterLine Bangkok")
    st.caption("Bangkok Metropolitan Administration")

    neighborhood = st.selectbox("District", list(NEIGHBORHOODS.keys()), index=0)
    nbhd_info    = NEIGHBORHOODS[neighborhood]
    station_id   = NEIGHBORHOOD_STATION.get(neighborhood)
    station      = next((s for s in BMA_STATIONS if s["id"] == station_id), None)

    st.divider()
    st.markdown("**Current Conditions**")

    if wx["monsoon_active"]:
        st.warning("🌧️ Monsoon season active (May–Oct)")
    else:
        st.info("☀️ Dry season")

    st.metric("Rainfall (now)",   f"{wx['precip_now_mm']:.1f} mm/hr")
    st.metric("Wind Speed",       f"{wx['wind_kmh']:.0f} km/h")
    st.metric("12h Precip",       f"{wx['total_12h_mm']:.1f} mm")
    st.metric("Conditions",       _weather_description(wx["weather_code"]))

    st.divider()
    st.markdown("**Chao Phraya River** *(demo)*")
    cp_level = 2.1 if wx["precip_now_mm"] > 10 else 1.1
    cp_color = "#ef4444" if cp_level >= 2.5 else "#f59e0b" if cp_level >= 1.8 else "#10b981"
    st.markdown(
        f"<div style='background:#1e293b;border-left:3px solid {cp_color};"
        f"border-radius:0 8px 8px 0;padding:8px 12px;color:#f1f5f9;font-size:0.85rem;'>"
        f"<b style='color:{cp_color};'>{'⚠️ ELEVATED' if cp_level >= 1.8 else 'NORMAL'}</b><br>"
        f"Water level: <b>{cp_level:.1f} m</b> (danger: 2.5 m)<br>"
        f"Trend: {'↑ Rising' if wx['precip_now_mm'] > 5 else '→ Stable'}"
        f"</div>", unsafe_allow_html=True)

    st.divider()
    st.markdown("**BMA Drainage Station**")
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
    st.caption("Data: Open-Meteo · OSM · BMA (demo)")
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

        base_in = _base_in_from_rain(wx["precip_now_mm"])
        scored  = score_streets(streets, base_in, station)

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

        for ps in BMA_STATIONS:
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
          <span style='color:#10b981;'>●</span> BMA Station — OK &nbsp;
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
    if wx["precip_now_mm"] > 30:  risk_score = min(100, risk_score + 15)
    elif wx["precip_now_mm"] > 15: risk_score = min(100, risk_score + 8)
    if wx["monsoon_active"]:       risk_score = min(100, risk_score + 5)
    if station and station["status"] == "DEGRADED": risk_score = min(100, risk_score + 10)

    if risk_score >= 75:   rl, rc = "CRITICAL", "#a855f7"
    elif risk_score >= 50: rl, rc = "HIGH",     "#ef4444"
    elif risk_score >= 25: rl, rc = "MODERATE", "#f59e0b"
    else:                  rl, rc = "LOW",       "#10b981"

    m1.metric("Flood Risk",    rl)
    m2.metric("Rain Now",      f"{wx['precip_now_mm']:.1f} mm/hr")
    m3.metric("Wind",          f"{wx['wind_kmh']:.0f} km/h")
    m4.metric("12h Total",     f"{wx['total_12h_mm']:.1f} mm")
    m5.metric("Conditions",    _weather_description(wx["weather_code"]))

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
        st.subheader("BMA Drainage Stations")
        for ps in BMA_STATIONS:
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
        st.subheader("Bangkok Flood Context")
        month_name = datetime.now().strftime("%B")
        if wx["monsoon_active"]:
            st.markdown(
                f"<div style='background:#1e293b;border-left:4px solid #ef4444;"
                f"border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
                f"<b style='color:#ef4444;'>🌧️ Monsoon Active — {month_name}</b><br>"
                f"<span style='color:#cbd5e1;font-size:0.85rem;'>"
                f"Bangkok sits 1–2 m above sea level on the Gulf of Thailand delta. "
                f"The city sinks ~1 cm/year due to groundwater extraction. "
                f"BMA operates 420+ pumping stations and 2,600 km of drainage canals (klongs)."
                f"</span></div>", unsafe_allow_html=True)
        else:
            st.markdown(
                f"<div style='background:#1e293b;border-left:4px solid #10b981;"
                f"border-radius:0 8px 8px 0;padding:10px 14px;margin-bottom:10px;'>"
                f"<b style='color:#10b981;'>☀️ Dry Season — {month_name}</b><br>"
                f"<span style='color:#cbd5e1;font-size:0.85rem;'>"
                f"Chao Phraya at low stage. Canal system managing normally. "
                f"Gulf tidal influence minimal. Next monsoon onset: May."
                f"</span></div>", unsafe_allow_html=True)

        st.markdown("**Notable Flood Events**")
        for ev in HISTORIC_EVENTS:
            intensity = min(int(ev["rain_mm"] / 1400 * 100), 100)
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
        "<b>🌍 WaterLine Global Platform</b> — This Bangkok deployment uses Open-Meteo global "
        "weather forecasts and OpenStreetMap street data — the same open-data stack as WaterLine NOLA "
        "and WaterLine Mumbai. BMA drainage station data is representative demo data. A full deployment "
        "would integrate live BMA SCADA telemetry and Royal Irrigation Department Chao Phraya gauge feeds."
        "</div>", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# TAB 3 — SIMULATOR
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Bangkok Storm Simulator")
    st.caption("Project flood conditions across Bangkok's canal and drainage network.")

    preset_cols     = st.columns(4)
    selected_preset = st.session_state.get("bkk_preset", None)

    for i, key in enumerate(PRESETS.keys()):
        p = PRESETS[key]
        if preset_cols[i].button(p["label"], key=f"bkk_preset_{key}", use_container_width=True):
            st.session_state["bkk_preset"] = key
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
                                 help="2011 floods averaged ~55 mm/hr at peak. BMA capacity: ~18 mm/hr.")
        sim_cp       = st.slider("Chao Phraya Level (m)", 0.0, 6.0, float(_d["chao_phraya_m"]), step=0.1,
                                 help="Danger threshold: 2.5 m. 2011 floods: 3.8 m. Catastrophic: 5.0+ m.")
        sim_drainage = st.slider("BMA Drainage Capacity (%)", 0, 100, int(_d["drainage_pct"]),
                                 help="100% = all 420+ BMA pump stations fully operational.")
    with sc2:
        sim_duration = st.slider("Storm Duration (hours)", 1, 24, int(_d["duration_hr"]))
        sim_surge    = st.slider("Gulf of Thailand Surge (m)", 0.0, 3.0, float(_d["surge_m"]), step=0.1,
                                 help="Surge above 1.2 m backs up klong outfall gates across coastal districts.")

    sim_base   = _project_depth(sim_rain, sim_duration, sim_cp, sim_surge, sim_drainage)
    rf         = _river_factor(sim_cp)
    sf         = _surge_factor(sim_surge)
    wind_equiv = sim_surge * 65 + sim_rain * 0.8
    wind_lbl, wind_color = _typhoon_category(wind_equiv)

    st.divider()
    sm1, sm2, sm3, sm4, sm5 = st.columns(5)
    sm1.metric("Peak Depth",      f"{sim_base:.1f} in")
    sm2.metric("Rainfall",        f"{sim_rain} mm/hr")
    sm3.metric("Chao Phraya",     f"{sim_cp:.1f} m",
               delta="⚠️ DANGER" if sim_cp >= 2.5 else "Normal",
               delta_color="inverse" if sim_cp >= 2.5 else "normal")
    sm4.metric("Gulf Surge",      f"{sim_surge:.1f} m")
    sm5.metric("BMA Drainage",    f"{sim_drainage}%")

    st.markdown(
        f"<div style='background:#1e293b;border-left:4px solid {wind_color};"
        f"border-radius:0 8px 8px 0;padding:8px 14px;margin:6px 0;'>"
        f"<b style='color:{wind_color};'>🌀 {wind_lbl}</b>"
        f"<span style='color:#cbd5e1;font-size:0.85rem;'> &nbsp;·&nbsp; "
        f"Chao Phraya backpressure: {round((1-rf)*100):.0f}% drainage reduction &nbsp;·&nbsp; "
        f"Gulf surge reduction: {round((1-sf)*100):.0f}% &nbsp;·&nbsp; "
        f"{'⚠️ River at DANGER LEVEL' if sim_cp >= 2.5 else 'River normal'}"
        f"</span></div>", unsafe_allow_html=True)

    if sim_cp >= 3.5:
        st.error("⚠️ Chao Phraya at critical level — floodgate system overwhelmed. Eastern lowlands (Bang Na, Prawet) expect severe inundation.")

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

        for ps in BMA_STATIONS:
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
    timeline = _build_timeline(sim_rain, sim_duration, sim_cp, sim_surge, sim_drainage)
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
                           p["chao_phraya_m"], p["surge_m"], p["drainage_pct"])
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

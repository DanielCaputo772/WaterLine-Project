"""
WaterLine Global — Command Center
One platform, 8 cities, 4 continents, 100% open data.
"""
from __future__ import annotations

from datetime import datetime, timezone

import folium
import requests
import streamlit as st
from streamlit_folium import st_folium

st.set_page_config(
    page_title="WaterLine Global",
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
h1 { border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; margin-bottom: 0.5rem; }
[data-testid="stSidebar"] { border-right: 1px solid #e2e8f0; }
</style>
""", unsafe_allow_html=True)

# ── City registry ──────────────────────────────────────────────────────────────
CITIES: dict[str, dict] = {
    "New Orleans": {
        "lat": 29.9511, "lon": -90.0715,
        "port": 8501, "region": "North America", "flag": "🇺🇸",
        "tagline": "Hurricane & storm surge · Mississippi River Delta",
        "deployment": 1,
    },
    "Mumbai": {
        "lat": 19.0760, "lon": 72.8777,
        "port": 8502, "region": "Asia", "flag": "🇮🇳",
        "tagline": "Monsoon flooding · Mithi River · Arabian Sea surge",
        "deployment": 2,
    },
    "Houston": {
        "lat": 29.7604, "lon": -95.3698,
        "port": 8503, "region": "North America", "flag": "🇺🇸",
        "tagline": "Bayou flooding · Hurricane · Harris County drainage",
        "deployment": 3,
    },
    "Bangkok": {
        "lat": 13.7563, "lon": 100.5018,
        "port": 8504, "region": "Asia", "flag": "🇹🇭",
        "tagline": "Chao Phraya River · Canal system · Gulf of Thailand surge",
        "deployment": 4,
    },
    "Jakarta": {
        "lat": -6.2088, "lon": 106.8456,
        "port": 8505, "region": "Asia", "flag": "🇮🇩",
        "tagline": "Ciliwung River · Java Sea · Land subsidence crisis",
        "deployment": 5,
    },
    "London": {
        "lat": 51.5074, "lon": -0.1278,
        "port": 8506, "region": "Europe", "flag": "🇬🇧",
        "tagline": "Thames Barrier · Tidal surge · River Thames flooding",
        "deployment": 6,
    },
    "Miami": {
        "lat": 25.7617, "lon": -80.1918,
        "port": 8507, "region": "North America", "flag": "🇺🇸",
        "tagline": "King tides · Hurricane surge · Sea level rise",
        "deployment": 7,
    },
    "Seattle": {
        "lat": 47.6062, "lon": -122.3321,
        "port": 8508, "region": "North America", "flag": "🇺🇸",
        "tagline": "Atmospheric rivers · Duwamish River · Pineapple Express",
        "deployment": 8,
    },
}

# ── Historical scenarios ────────────────────────────────────────────────────────
SCENARIOS: dict[str, dict] = {
    "gulf2005": {
        "label": "🌀 2005 Gulf Coast Season",
        "subtitle": "Katrina · Rita · Wilma — Three cities, one catastrophic season",
        "color": "#ef4444",
        "window": "August 29 – October 24, 2005",
        "description": (
            "The 2005 Atlantic hurricane season was the most active on record. "
            "Within 60 days, three major hurricanes struck three WaterLine cities in rapid succession — "
            "the same Gulf Coast infrastructure network, hit three times before it could recover."
        ),
        "city_impacts": {
            "New Orleans": {
                "event": "Hurricane Katrina — Aug 29",
                "severity": "CATASTROPHIC",
                "depth_in": 18.5,
                "color": "#7f1d1d",
                "note": "Cat 4 landfall. Federal levee system failed. 80% of city submerged. 1,833 deaths · $125B damage · 400,000 displaced.",
            },
            "Houston": {
                "event": "Hurricane Rita — Sep 24",
                "severity": "SEVERE",
                "depth_in": 8.0,
                "color": "#ef4444",
                "note": "Cat 5 tracked directly toward Houston — largest peacetime evacuation in US history. 3M residents fled. $10B damage.",
            },
            "Miami": {
                "event": "Hurricane Wilma — Oct 24",
                "severity": "MAJOR",
                "depth_in": 6.5,
                "color": "#f97316",
                "note": "Cat 3 landfall. Fastest-intensifying Atlantic hurricane ever recorded. Power outages across Miami-Dade for 2+ weeks.",
            },
        },
        "tracks": [
            {"name": "Katrina", "color": "#7f1d1d",
             "coords": [[23.2,-75.1],[25.5,-80.2],[24.0,-83.0],[25.5,-86.0],[27.5,-88.5],[29.95,-89.6]]},
            {"name": "Rita", "color": "#ef4444",
             "coords": [[21.0,-71.0],[24.0,-78.5],[25.1,-80.6],[25.6,-84.5],[27.0,-88.5],[29.0,-92.2],[29.7,-93.9]]},
            {"name": "Wilma", "color": "#f97316",
             "coords": [[17.5,-78.0],[19.0,-82.0],[20.0,-87.0],[21.5,-87.5],[24.5,-83.0],[25.7,-80.2]]},
        ],
    },

    "atlantic2017": {
        "label": "🔴 2017 Atlantic Season",
        "subtitle": "Harvey · Irma — $175B in damage, three weeks apart",
        "color": "#f97316",
        "window": "August 25 – September 10, 2017",
        "description": (
            "2017 produced two of the five costliest natural disasters in US history within three weeks. "
            "Harvey stalled over Houston and dumped 60 inches of rain — the most from any US storm ever. "
            "Irma became one of the strongest Atlantic hurricanes on record before striking South Florida. "
            "Harvey's rainfall bands extended into Louisiana, flooding New Orleans streets with no direct landfall."
        ),
        "city_impacts": {
            "Houston": {
                "event": "Hurricane Harvey — Aug 25–Sep 2",
                "severity": "CATASTROPHIC",
                "depth_in": 22.0,
                "color": "#7f1d1d",
                "note": "60 inches of rain in 4 days. Most rainfall from any US storm in history. Addicks & Barker reservoirs overflowed. $125B damage · 36 deaths in Harris County.",
            },
            "Miami": {
                "event": "Hurricane Irma — Sep 10",
                "severity": "SEVERE",
                "depth_in": 9.5,
                "color": "#ef4444",
                "note": "Cat 4 at Florida landfall with 6.5 ft storm surge. 6.7M Floridians evacuated — largest evacuation in Florida history. $50B+ statewide damage.",
            },
            "New Orleans": {
                "event": "Harvey Rainfall Bands — Sep 2017",
                "severity": "MODERATE",
                "depth_in": 4.2,
                "color": "#f59e0b",
                "note": "Harvey's outer rain bands extended into Louisiana. Drainage system overwhelmed. Mid-City and Gentilly flooded despite no direct landfall.",
            },
        },
        "tracks": [
            {"name": "Harvey", "color": "#7f1d1d",
             "coords": [[13.0,-56.0],[15.5,-63.0],[17.5,-72.0],[19.0,-77.0],[21.5,-82.0],[24.0,-87.0],[27.5,-93.0],[29.7,-95.4]]},
            {"name": "Irma", "color": "#ef4444",
             "coords": [[16.1,-24.5],[17.0,-35.0],[17.5,-45.0],[18.0,-55.0],[18.5,-62.0],[19.0,-66.0],[20.5,-74.0],[22.5,-78.5],[24.5,-81.0],[25.7,-80.2]]},
        ],
    },

    "global2011": {
        "label": "🌍 2011 Global Flood Year",
        "subtitle": "Bangkok · Jakarta · Mumbai · New Orleans · London — Five cities, three continents",
        "color": "#3b82f6",
        "window": "January – December 2011",
        "description": (
            "2011 was the most expensive flood year in recorded history, driven by a record La Niña event. "
            "While catastrophic flooding engulfed Southeast Asia, the Mississippi River crested near record highs "
            "and the UK experienced its wettest autumn in 30 years. "
            "Five WaterLine cities on three continents were severely impacted within a single calendar year — "
            "with no direct connection between the events."
        ),
        "city_impacts": {
            "Bangkok": {
                "event": "Great Floods — Oct–Dec 2011",
                "severity": "CATASTROPHIC",
                "depth_in": 20.0,
                "color": "#7f1d1d",
                "note": "Worst floods in 50 years. One-third of Thailand submerged. 7 major industrial estates inundated. $45B damage · 800 deaths across Thailand.",
            },
            "Jakarta": {
                "event": "Seasonal Flooding — Jan–Feb 2011",
                "severity": "SEVERE",
                "depth_in": 10.5,
                "color": "#ef4444",
                "note": "Ciliwung River breached across central Jakarta. 35,000+ displaced. Significant subsidence-driven flooding repeated throughout the year.",
            },
            "Mumbai": {
                "event": "Monsoon Season 2011",
                "severity": "MAJOR",
                "depth_in": 7.5,
                "color": "#f97316",
                "note": "Above-average monsoon season. Mithi River repeatedly elevated. Multiple neighborhoods flooded across the city. 100+ deaths across Maharashtra.",
            },
            "New Orleans": {
                "event": "Mississippi River Crest — May 2011",
                "severity": "MAJOR",
                "depth_in": 6.8,
                "color": "#f97316",
                "note": "Mississippi crested at near-record 17.3 ft at New Orleans. Morganza Spillway opened for first time since 1973. Widespread rural flooding across Louisiana.",
            },
            "London": {
                "event": "Autumn Flooding — Nov 2011",
                "severity": "MODERATE",
                "depth_in": 3.5,
                "color": "#f59e0b",
                "note": "Wettest November in 30 years across England. Thames tributaries flooded across multiple boroughs. £500M+ in damage across England and Wales.",
            },
        },
        "tracks": [],
    },

    "concurrent2021": {
        "label": "⚡ 2021 Concurrent Global Events",
        "subtitle": "Ida · Mumbai · Bangkok · Jakarta · Seattle — Six cities, one season",
        "color": "#a855f7",
        "window": "February – November 2021",
        "description": (
            "2021 demonstrated the emerging reality of simultaneous global flood disasters. "
            "While Hurricane Ida devastated New Orleans on the 16th anniversary of Katrina, "
            "record monsoon flooding struck Mumbai and Bangkok, the Ciliwung overtopped in Jakarta, "
            "and a historic atmospheric river shut down the Pacific Northwest. "
            "Six WaterLine cities were severely impacted within the same nine-month window."
        ),
        "city_impacts": {
            "New Orleans": {
                "event": "Hurricane Ida — Aug 29",
                "severity": "CATASTROPHIC",
                "depth_in": 16.5,
                "color": "#7f1d1d",
                "note": "Cat 4 landfall on the 16th anniversary of Katrina. Entire transmission grid failed — longest power outage in Louisiana history. $75B damage.",
            },
            "Mumbai": {
                "event": "July 2021 Monsoon Floods",
                "severity": "SEVERE",
                "depth_in": 11.0,
                "color": "#ef4444",
                "note": "592 mm in 24 hours — second highest single-day rainfall in Mumbai history. Andheri subway flooded. 30+ deaths. Dharavi and Kurla submerged for days.",
            },
            "Jakarta": {
                "event": "February 2021 Floods",
                "severity": "MAJOR",
                "depth_in": 8.5,
                "color": "#f97316",
                "note": "Extreme rainfall Feb 19–20 caused Ciliwung to crest. Multiple central districts underwater. 40,000+ residents displaced within 24 hours.",
            },
            "Seattle": {
                "event": "Atmospheric River — Nov 2021",
                "severity": "MAJOR",
                "depth_in": 7.8,
                "color": "#f97316",
                "note": "AR5-category event. $1B+ damage across Pacific Northwest. I-5 closed, Highway 1 destroyed. Worst Pacific Northwest flood disaster in decades.",
            },
            "Bangkok": {
                "event": "Sep–Oct 2021 Floods",
                "severity": "MAJOR",
                "depth_in": 7.2,
                "color": "#f97316",
                "note": "480 mm above seasonal average. Northern suburbs and Lat Phrao canal belt severely flooded. BMA emergency pumping activated citywide.",
            },
            "Houston": {
                "event": "Ida Remnants — Sep 2021",
                "severity": "MODERATE",
                "depth_in": 4.0,
                "color": "#f59e0b",
                "note": "Ida's outer bands and separate Gulf convection caused localised flooding across Harris County. Multiple bayou reaches exceeded bankfull stage.",
            },
        },
        "tracks": [
            {"name": "Ida", "color": "#7f1d1d",
             "coords": [[14.0,-66.0],[16.0,-73.0],[18.0,-79.0],[21.0,-83.0],[24.5,-84.0],[27.5,-87.0],[29.95,-90.0]]},
        ],
    },
}

_HEADERS = {"User-Agent": "WaterLineGlobal/1.0 (tulane.edu competition)"}


# ── Weather fetch ──────────────────────────────────────────────────────────────
@st.cache_data(ttl=600, show_spinner=False)
def get_city_wx(lat: float, lon: float) -> dict:
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat, "longitude": lon,
                "current": "precipitation,wind_speed_10m,weather_code",
                "timezone": "auto",
            },
            headers=_HEADERS, timeout=8,
        )
        if r.ok:
            cur = r.json().get("current", {})
            return {
                "precip_mm":    float(cur.get("precipitation", 0) or 0),
                "wind_kmh":     float(cur.get("wind_speed_10m", 0) or 0),
                "weather_code": int(cur.get("weather_code", 0) or 0),
                "ok": True,
            }
    except Exception:
        pass
    return {"precip_mm": 0.0, "wind_kmh": 0.0, "weather_code": 0, "ok": False}


def _risk(precip_mm: float, wind_kmh: float) -> tuple[str, str]:
    if precip_mm >= 25 or wind_kmh >= 80: return "CRITICAL", "#ef4444"
    if precip_mm >= 10 or wind_kmh >= 50: return "HIGH",     "#f97316"
    if precip_mm >= 3  or wind_kmh >= 30: return "MODERATE", "#f59e0b"
    return "LOW", "#10b981"


def _wx_icon(code: int) -> str:
    if code == 0:  return "☀️"
    if code <= 3:  return "⛅"
    if code <= 49: return "🌫️"
    if code <= 67: return "🌧️"
    if code <= 82: return "🌦️"
    if code <= 99: return "⛈️"
    return "🌡️"


# ── Fetch live conditions ──────────────────────────────────────────────────────
with st.spinner("Fetching live conditions for all 8 cities…"):
    city_data: dict[str, dict] = {}
    for city, info in CITIES.items():
        wx = get_city_wx(info["lat"], info["lon"])
        rl, rc = _risk(wx["precip_mm"], wx["wind_kmh"])
        city_data[city] = {**info, **wx, "risk_label": rl, "risk_color": rc}

# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🌊 WaterLine")
    st.markdown("### Global Command Center")
    st.caption("Flood resilience intelligence at scale")

    st.divider()

    c1, c2 = st.columns(2)
    c1.metric("Cities", "8")
    c2.metric("Continents", "4")
    c1.metric("APIs", "Open only")
    c2.metric("Proprietary", "None")

    st.divider()
    st.markdown("**Live Risk Status**")

    for city, d in city_data.items():
        rc   = d["risk_color"]
        icon = _wx_icon(d["weather_code"])
        st.markdown(
            f"<div style='display:flex;justify-content:space-between;align-items:center;"
            f"padding:5px 2px;border-bottom:1px solid #e2e8f0;'>"
            f"<span style='font-size:0.8rem;color:#0f172a;'>{d['flag']} {city}</span>"
            f"<span style='display:flex;align-items:center;gap:6px;'>"
            f"<span style='color:#64748b;font-size:0.75rem;'>{icon} {d['precip_mm']:.1f} mm</span>"
            f"<span style='background:{rc};color:white;border-radius:4px;"
            f"padding:2px 7px;font-size:0.70rem;font-weight:700;'>{d['risk_label']}</span>"
            f"</span></div>",
            unsafe_allow_html=True,
        )

    st.divider()
    active   = sum(1 for d in city_data.values() if d["risk_label"] != "LOW")
    critical = sum(1 for d in city_data.values() if d["risk_label"] == "CRITICAL")
    if critical:
        st.error(f"🚨 {critical} city{'s' if critical > 1 else ''} at CRITICAL risk")
    elif active:
        st.warning(f"⚠️ {active} {'cities' if active > 1 else 'city'} with elevated risk")
    else:
        st.success("✅ All cities normal conditions")

    st.divider()
    st.caption(f"Updated: {datetime.now(timezone.utc).strftime('%H:%M UTC')}")
    st.caption("Data: Open-Meteo · NOAA NWS · USGS · OpenStreetMap")
    st.caption("WaterLine Global · Tulane Freeman School")

# ── Header ─────────────────────────────────────────────────────────────────────
st.title("🌊 WaterLine Global")
st.caption("Real-time flood risk intelligence · 8 deployed cities · 4 continents · 100% open data")

# ── Tabs ───────────────────────────────────────────────────────────────────────
tab_live, tab_sim = st.tabs(["🌍 Live Status", "⛈️ Historical Scenarios"])


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 1 — LIVE STATUS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_live:
    m = folium.Map(location=[25, 10], zoom_start=2, tiles="CartoDB positron", min_zoom=1)

    for city, d in city_data.items():
        rc   = d["risk_color"]
        icon = _wx_icon(d["weather_code"])
        popup_html = (
            f"<div style='font-family:sans-serif;font-size:13px;color:#0f172a;min-width:210px;'>"
            f"<b style='font-size:15px;'>{d['flag']} {city}</b><br>"
            f"<span style='color:#64748b;font-size:11px;'>{d['region']} · Deployment {d['deployment']} of 8</span>"
            f"<br><br>"
            f"<span style='background:{rc};color:white;border-radius:4px;padding:3px 9px;"
            f"font-size:11px;font-weight:700;'>{d['risk_label']}</span>"
            f"<br><br>"
            f"<b>Rainfall:</b> {d['precip_mm']:.1f} mm/hr &nbsp; {icon}<br>"
            f"<b>Wind:</b> {d['wind_kmh']:.0f} km/h<br><br>"
            f"<span style='font-size:11px;color:#64748b;'>{d['tagline']}</span><br><br>"
            f"<a href='http://localhost:{d['port']}' target='_blank' "
            f"style='display:block;text-align:center;background:#0ea5e9;color:white;"
            f"border-radius:6px;padding:6px 10px;font-size:12px;font-weight:600;"
            f"text-decoration:none;'>Open Dashboard →</a>"
            f"</div>"
        )
        folium.CircleMarker(
            location=[d["lat"], d["lon"]],
            radius=14,
            color="white", weight=2.5,
            fill=True, fill_color=rc, fill_opacity=0.92,
            popup=folium.Popup(popup_html, max_width=240),
            tooltip=f"{d['flag']} {city} — {d['risk_label']} · {d['precip_mm']:.1f} mm/hr",
        ).add_to(m)

    m.get_root().html.add_child(folium.Element("""
    <div style='position:fixed;bottom:20px;right:20px;z-index:9999;
                background:white;border:1px solid #e2e8f0;border-radius:8px;
                padding:10px 14px;font-size:12px;color:#0f172a;
                box-shadow:0 2px 8px rgba(0,0,0,0.1);'>
      <b style='font-size:11px;letter-spacing:0.05em;'>LIVE FLOOD RISK</b><br>
      <div style='margin-top:5px;'>
        <span style='color:#10b981;font-size:15px;'>●</span> Low &nbsp;
        <span style='color:#f59e0b;font-size:15px;'>●</span> Moderate<br>
        <span style='color:#f97316;font-size:15px;'>●</span> High &nbsp;
        <span style='color:#ef4444;font-size:15px;'>●</span> Critical
      </div>
      <div style='margin-top:6px;color:#94a3b8;font-size:10px;'>Click pin for details</div>
    </div>"""))

    st_folium(m, width=None, height=500, returned_objects=[])
    st.divider()

    active   = sum(1 for d in city_data.values() if d["risk_label"] != "LOW")
    critical = sum(1 for d in city_data.values() if d["risk_label"] == "CRITICAL")
    p1, p2, p3, p4, p5 = st.columns(5)
    p1.metric("Deployed Cities",  "8")
    p2.metric("Continents",       "4")
    p3.metric("Elevated Risk",    f"{active} of 8")
    p4.metric("Critical Alerts",  str(critical) if critical else "None")
    p5.metric("Data Stack",       "100% Open")

    st.divider()
    st.subheader("Deployed City Dashboards")
    st.caption("Each card shows live conditions · Click to open the full city dashboard")

    cols = st.columns(4)
    for i, (city, d) in enumerate(city_data.items()):
        rc   = d["risk_color"]
        icon = _wx_icon(d["weather_code"])
        with cols[i % 4]:
            st.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-top:3px solid {rc};border-radius:10px;padding:16px;"
                f"margin-bottom:12px;min-height:195px;'>"
                f"<div style='font-size:1.05rem;font-weight:700;color:#f1f5f9;'>"
                f"{d['flag']} {city}</div>"
                f"<div style='color:#475569;font-size:0.72rem;margin-bottom:10px;'>"
                f"{d['region']} &nbsp;·&nbsp; Deployment {d['deployment']} of 8</div>"
                f"<div style='margin-bottom:8px;display:flex;align-items:center;gap:8px;'>"
                f"<span style='background:{rc};color:white;border-radius:4px;"
                f"padding:3px 9px;font-size:0.72rem;font-weight:700;'>{d['risk_label']}</span>"
                f"<span style='color:#94a3b8;font-size:0.78rem;'>{icon} {d['precip_mm']:.1f} mm/hr</span>"
                f"</div>"
                f"<div style='color:#64748b;font-size:0.70rem;margin-bottom:14px;line-height:1.4;'>"
                f"{d['tagline']}</div>"
                f"<a href='http://localhost:{d['port']}' target='_blank' "
                f"style='display:block;text-align:center;background:#0ea5e9;color:white;"
                f"border-radius:6px;padding:7px;font-size:0.78rem;font-weight:600;"
                f"text-decoration:none;'>Open Dashboard →</a>"
                f"</div>",
                unsafe_allow_html=True,
            )

    st.divider()
    st.markdown(
        "<div style='background:#f1f5f9;border:1px solid #e2e8f0;border-radius:8px;"
        "padding:14px 18px;font-size:0.82rem;color:#374151;'>"
        "<b>🌍 WaterLine Global Platform</b> — One open-data stack, deployed across 8 cities on 4 continents. "
        "Each city deployment uses real-time weather APIs (Open-Meteo, NOAA NWS, USGS), "
        "OpenStreetMap street geometry, and city-specific flood physics — "
        "with no proprietary data sources and no vendor contracts. "
        "Expanding to a new city requires only local drainage parameters and OSM street coverage."
        "</div>",
        unsafe_allow_html=True,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# TAB 2 — HISTORICAL SCENARIOS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_sim:
    st.markdown("### Multi-City Historical Events")
    st.caption(
        "Major flood events that impacted multiple WaterLine cities simultaneously or within the same season. "
        "Select a scenario to see which cities were affected and how severely."
    )

    # ── Scenario selector ──────────────────────────────────────────────────────
    scen_cols = st.columns(4)
    selected  = st.session_state.get("hub_scenario", None)

    for i, (key, s) in enumerate(SCENARIOS.items()):
        if scen_cols[i].button(s["label"], key=f"hub_scen_{key}", use_container_width=True):
            st.session_state["hub_scenario"] = key
            st.rerun()

    if not selected or selected not in SCENARIOS:
        st.markdown("<br>", unsafe_allow_html=True)
        # Teaser grid showing all 4 scenarios
        t1, t2, t3, t4 = st.columns(4)
        for col, (key, s) in zip([t1, t2, t3, t4], SCENARIOS.items()):
            n_cities = len(s["city_impacts"])
            col.markdown(
                f"<div style='background:#1e293b;border:1px solid #334155;"
                f"border-top:3px solid {s['color']};border-radius:10px;"
                f"padding:16px;min-height:160px;'>"
                f"<div style='font-size:0.95rem;font-weight:700;color:#f1f5f9;margin-bottom:6px;'>"
                f"{s['label']}</div>"
                f"<div style='color:#64748b;font-size:0.75rem;margin-bottom:12px;line-height:1.4;'>"
                f"{s['subtitle']}</div>"
                f"<div style='color:#94a3b8;font-size:0.72rem;'>📅 {s['window']}</div>"
                f"<div style='margin-top:8px;'>"
                f"<span style='background:{s['color']};color:white;border-radius:4px;"
                f"padding:3px 8px;font-size:0.70rem;font-weight:700;'>"
                f"{n_cities} cities affected</span>"
                f"</div></div>",
                unsafe_allow_html=True,
            )
        st.markdown("<br>", unsafe_allow_html=True)
        st.info("☝️ Select a scenario above to load the event on the map.")

    else:
        scen        = SCENARIOS[selected]
        sc          = scen["color"]
        impacts     = scen["city_impacts"]
        affected    = set(impacts.keys())

        # ── Scenario header ────────────────────────────────────────────────────
        st.markdown(
            f"<div style='background:#1e293b;border-left:4px solid {sc};"
            f"border-radius:0 10px 10px 0;padding:14px 18px;margin:12px 0;'>"
            f"<div style='font-size:1.1rem;font-weight:700;color:#f1f5f9;'>{scen['label']}</div>"
            f"<div style='color:#94a3b8;font-size:0.78rem;margin:4px 0 10px;'>📅 {scen['window']}</div>"
            f"<div style='color:#cbd5e1;font-size:0.85rem;line-height:1.6;'>{scen['description']}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        # ── Scenario map ───────────────────────────────────────────────────────
        sim_map = folium.Map(location=[25, 10], zoom_start=2,
                             tiles="CartoDB positron", min_zoom=1)

        # Storm tracks
        for track in scen.get("tracks", []):
            folium.PolyLine(
                track["coords"],
                color=track["color"],
                weight=3.5,
                opacity=0.85,
                dash_array="8 4",
                tooltip=f"🌀 {track['name']} track",
            ).add_to(sim_map)
            # Origin marker
            folium.CircleMarker(
                location=track["coords"][0],
                radius=5,
                color=track["color"],
                fill=True, fill_color=track["color"], fill_opacity=1,
                tooltip=f"{track['name']} — formation point",
            ).add_to(sim_map)

        # City pins
        for city, d in CITIES.items():
            if city in affected:
                imp    = impacts[city]
                rc     = imp["color"]
                radius = 16
                popup_html = (
                    f"<div style='font-family:sans-serif;font-size:13px;"
                    f"color:#0f172a;min-width:220px;'>"
                    f"<b style='font-size:14px;'>{d['flag']} {city}</b><br>"
                    f"<span style='color:#64748b;font-size:11px;'>{imp['event']}</span>"
                    f"<br><br>"
                    f"<span style='background:{rc};color:white;border-radius:4px;"
                    f"padding:3px 9px;font-size:11px;font-weight:700;'>"
                    f"{imp['severity']}</span>"
                    f"<br><br>"
                    f"<b>Peak depth:</b> ~{imp['depth_in']:.0f} in<br><br>"
                    f"<span style='font-size:11px;color:#374151;'>{imp['note']}</span>"
                    f"<br><br>"
                    f"<a href='http://localhost:{d['port']}' target='_blank' "
                    f"style='display:block;text-align:center;background:#0ea5e9;color:white;"
                    f"border-radius:6px;padding:5px;font-size:11px;font-weight:600;"
                    f"text-decoration:none;'>Open Dashboard →</a>"
                    f"</div>"
                )
                folium.CircleMarker(
                    location=[d["lat"], d["lon"]],
                    radius=radius,
                    color="white", weight=3,
                    fill=True, fill_color=rc, fill_opacity=0.95,
                    popup=folium.Popup(popup_html, max_width=250),
                    tooltip=f"{d['flag']} {city} — {imp['severity']}",
                ).add_to(sim_map)
            else:
                # Unaffected city — small grey pin
                folium.CircleMarker(
                    location=[d["lat"], d["lon"]],
                    radius=7,
                    color="#94a3b8", weight=1.5,
                    fill=True, fill_color="#cbd5e1", fill_opacity=0.6,
                    tooltip=f"{d['flag']} {city} — Not affected",
                ).add_to(sim_map)

        # Map legend
        severity_legend = "".join([
            f"<span style='color:{c};font-size:14px;'>●</span> {lbl} &nbsp;"
            for lbl, c in [
                ("Catastrophic", "#7f1d1d"), ("Severe", "#ef4444"),
                ("Major", "#f97316"), ("Moderate", "#f59e0b"),
            ]
        ])
        if scen["tracks"]:
            track_names = " · ".join(t["name"] for t in scen["tracks"])
            track_note  = f"<div style='margin-top:5px;color:#64748b;font-size:10px;'>--- Track: {track_names}</div>"
        else:
            track_note = ""

        sim_map.get_root().html.add_child(folium.Element(
            f"<div style='position:fixed;bottom:20px;right:20px;z-index:9999;"
            f"background:white;border:1px solid #e2e8f0;border-radius:8px;"
            f"padding:10px 14px;font-size:12px;color:#0f172a;"
            f"box-shadow:0 2px 8px rgba(0,0,0,0.1);'>"
            f"<b style='font-size:11px;'>IMPACT SEVERITY</b><br>"
            f"<div style='margin-top:5px;'>{severity_legend}</div>"
            f"<div style='margin-top:4px;color:#94a3b8;font-size:10px;'>"
            f"<span style='color:#cbd5e1;'>●</span> Not affected</div>"
            f"{track_note}"
            f"</div>"
        ))

        st_folium(sim_map, width=None, height=500, returned_objects=[])

        st.divider()

        # ── Impact summary metrics ─────────────────────────────────────────────
        n_affected  = len(affected)
        max_depth   = max(v["depth_in"] for v in impacts.values())
        worst_city  = max(impacts, key=lambda c: impacts[c]["depth_in"])
        continents  = len({CITIES[c]["region"] for c in affected})

        sm1, sm2, sm3, sm4 = st.columns(4)
        sm1.metric("Cities Affected",   str(n_affected))
        sm2.metric("Continents",        str(continents))
        sm3.metric("Worst Impacted",    worst_city)
        sm4.metric("Peak Depth",        f"~{max_depth:.0f} in")

        st.divider()

        # ── Per-city impact cards ──────────────────────────────────────────────
        st.subheader("City-by-City Impact")
        n = len(impacts)
        ncols = min(n, 3)
        card_cols = st.columns(ncols)

        for i, (city, imp) in enumerate(impacts.items()):
            rc   = imp["color"]
            flag = CITIES[city]["flag"]
            port = CITIES[city]["port"]
            depth_bar = min(int(imp["depth_in"] / 25 * 100), 100)

            with card_cols[i % ncols]:
                st.markdown(
                    f"<div style='background:#1e293b;border:1px solid #334155;"
                    f"border-top:3px solid {rc};border-radius:10px;"
                    f"padding:14px 16px;margin-bottom:12px;'>"

                    f"<div style='font-size:1rem;font-weight:700;color:#f1f5f9;'>"
                    f"{flag} {city}</div>"

                    f"<div style='color:#64748b;font-size:0.75rem;margin-bottom:8px;'>"
                    f"{imp['event']}</div>"

                    f"<span style='background:{rc};color:white;border-radius:4px;"
                    f"padding:3px 9px;font-size:0.72rem;font-weight:700;'>"
                    f"{imp['severity']}</span>"

                    f"<div style='margin:10px 0 4px;color:#94a3b8;font-size:0.72rem;'>"
                    f"Peak flood depth</div>"
                    f"<div style='background:#334155;border-radius:4px;height:6px;margin-bottom:4px;'>"
                    f"<div style='background:{rc};width:{depth_bar}%;height:6px;border-radius:4px;'></div>"
                    f"</div>"
                    f"<div style='color:#f1f5f9;font-size:0.8rem;font-weight:600;margin-bottom:10px;'>"
                    f"~{imp['depth_in']:.0f} inches</div>"

                    f"<div style='color:#94a3b8;font-size:0.75rem;line-height:1.5;margin-bottom:12px;'>"
                    f"{imp['note']}</div>"

                    f"<a href='http://localhost:{port}' target='_blank' "
                    f"style='display:block;text-align:center;background:#0f172a;"
                    f"border:1px solid #334155;color:#0ea5e9;"
                    f"border-radius:6px;padding:6px;font-size:0.75rem;font-weight:600;"
                    f"text-decoration:none;'>Open {city} Dashboard →</a>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

        # Cities not affected
        unaffected = [c for c in CITIES if c not in affected]
        if unaffected:
            st.caption(
                f"Not affected in this scenario: "
                + " · ".join(f"{CITIES[c]['flag']} {c}" for c in unaffected)
            )

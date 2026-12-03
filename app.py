"""Météo Alertes — Belgique. © 2026 David Vergucht.
Application Streamlit de surveillance météorologique locale.
"""
from __future__ import annotations
import html
import math
from datetime import timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import streamlit as st
from streamlit.components.v1 import iframe
from streamlit_searchbox import st_searchbox
from weekly import (confirmed_fog_hours, day_cloud_condition, ensemble, fog_levels, hero as render_forecast_hero,
                    render_charts, render_day, render_summary)
from localities import DEFAULT_LOCALITY, search_localities
from observations import (belgian_reports, charleroi_feel, closest_temperature,
                          nearby_observation, network_readings, reves_reading)
from reves_sky import REVES_COORDINATES, reves_banner_sky
from solar_display import daylight_times, sky_background
from satellite import satellite_sky
from official import COLORS as IRM_COLORS, COLOR_INDICATORS, ZONES, current_warnings, official_feed
from xml.etree.ElementTree import ParseError

BELGIAN_TIME = ZoneInfo('Europe/Brussels')
ICE_RISK_LABEL = 'Givre / Plaques de glace / Verglas'
FROST_LEVELS = ('Aucun risque', 'Faible', 'Modéré', 'Fort', 'Sévère')
PUBLIC_RISKS = {
    'verglas': 'Le risque de givre ou de plaques de glace est également présent.',
    'brouillard': 'De la brume ou du brouillard pourrait localement réduire la visibilité.',
    'neige': 'Des chutes de neige sont à prévoir par endroits.',
    'vent': 'De fortes rafales de vent sont à prévoir.',
    'pluie': 'Les modèles signalent un risque de fortes précipitations.',
    'orage': 'Des orages pourraient se développer localement.',
}

TZ = BELGIAN_TIME
MODELS = {
    'AROME France HD': ('forecast', 'meteofrance_arome_france_hd'),
    'ICON-D2': ('forecast', 'dwd_icon_d2_native'),
    'ECMWF IFS 9 km': ('forecast', 'ecmwf_ifs'),
    'ECMWF IFS 0,25°': ('forecast', 'ecmwf_ifs025'),
    'ICON-EU': ('forecast', 'dwd_icon_eu_native'),
    'ICON Global': ('forecast', 'icon_global'),
}
CONDITION_MODELS = ('AROME France HD', 'ICON-D2')
OPENING_MODELS = ('AROME France HD', 'ICON-D2', 'ECMWF IFS 0,25°', 'ICON Global')
WEEKLY_MODELS = ('AROME France HD', 'ICON-D2', 'ECMWF IFS 9 km', 'ECMWF IFS 0,25°', 'ICON-EU')
VIGILANCE_MODELS = tuple(name for name in WEEKLY_MODELS if name != 'ECMWF IFS 9 km')
# Minimum local inspiré des cumuls de référence de l’IRM, en mm sur 1 h, 6 h et 24 h.
RAIN_THRESHOLDS = ((20, 20, 25), (31, 41, 51), (50, 60, 100))
WINDY_EMBED_URL = 'https://embed.windy.com/embed.html'
TEMPERATURE_MAP = 'https://maps.meteo-be.net/temperature/recent/bel-m/_latest.fr.png'
REVES_WEBCAM = 'https://cams.meteo-be.net/reves/default/_latest.jpg'
PARAMS = {
    'temperature_2m':'temp', 'apparent_temperature':'feel', 'sunshine_duration':'sun', 'relative_humidity_2m':'rh',
    'dew_point_2m':'dew', 'precipitation':'rain', 'snowfall':'snow',
    'precipitation_probability':'rain_probability', 'wind_speed_10m':'wind', 'wind_gusts_10m':'gust',
    'is_day':'daylight', 'cloud_cover_low':'lowcloud', 'cloud_cover_mid':'midcloud',
    'cloud_cover_high':'highcloud', 'cloud_cover':'cloud',
    'visibility':'visibility', 'weather_code':'code',
    'soil_temperature_0cm':'ground', 'rain':'liquid', 'showers':'showers', 'cape':'cape',
}
EVENTS = [
    ('gel','❄️','Gel de l’air'),('gel_sol','❄️','Gel au sol'),
    ('verglas','🧊',ICE_RISK_LABEL),
    ('neige','🌨️','Neige'),('vent','💨','Vent violent'),
    ('pluie','🌧️','Fortes pluies'),('orage','⛈️','Orages'),
    ('brouillard','🌫️','Brouillard'),
]
LEVELS = ('Aucun risque', 'Faible', 'Modéré', 'Élevé', 'Très élevé')
FROST_KEYS = {'gel', 'gel_sol'}
FROST_CRITERIA = 'Faible dès 0 °C, modéré dès −5 °C, fort dès −10 °C et sévère dès −15 °C.'
CSS = '''
<style>
.block-container{max-width:1160px;padding-bottom:2rem}
[data-testid="stMainBlockContainer"], .block-container{padding-top:3.5rem!important}
#MainMenu,footer{visibility:hidden}
[data-testid="stToolbar"]{display:none}
[data-testid="stHeader"]{background:transparent}
.hero{background:linear-gradient(160deg,#2563eb 0%,#1e3a8a 46%,#020617 100%);color:white;
    border-radius:30px;padding:30px 26px 20px;margin:0 0 14px;box-shadow:0 14px 30px #0005}
.hero.hero-dusk{background:linear-gradient(160deg,#24558a,#224b83 52%,#071735)}
.hero.hero-night{background:linear-gradient(160deg,#122750,#101d3d 63%,#020617)}
.veil-icon{position:relative;display:inline-block;line-height:1.1}
.veil-icon::after{content:"";position:absolute;left:7%;right:3%;top:44%;height:30%;
    background:linear-gradient(to bottom,#f0f6ffa8 0 27%,transparent 27% 42%,#e5eef8cf 42% 71%,transparent 71% 82%,#eef5ff9c 82%);border-radius:50%;pointer-events:none}
.hero h1{font-size:34px;line-height:1.15;margin:0 0 10px;padding:0;color:#fff!important;font-weight:950}
.hero .sub{color:#e2e8fa;font-size:12px;margin:0}
.hero .hero-location{font-size:16px;font-weight:650;line-height:1.35;margin:0 0 8px}
.hero .hero-heading{font-size:16px;color:#e2e8fa;margin:9px 0 16px}
.forecast-current{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 10px}
.forecast-current .weather-icon{--icon-size:clamp(62px,21vw,82px);flex:0 0 auto}
.forecast-feel{font-size:21px;margin:6px 0 10px}
.forecast-temperature{font-size:clamp(46px,17vw,68px);line-height:1;font-weight:950;white-space:nowrap}
.forecast-condition{font-size:17px}
.weather-icon{--icon-size:25px;width:var(--icon-size);height:var(--icon-size);font-size:var(--icon-size);
    display:inline-flex;align-items:center;justify-content:center;vertical-align:middle;line-height:1}
.weather-icon img{width:100%;height:100%;object-fit:contain}
.fog-sun{position:relative;display:block;width:100%;height:100%}
.fog-sun img{position:absolute;height:auto}
.fog-sun img:first-child{width:84%;top:-5%;left:8%}
.fog-sun img:last-child{width:100%;height:38%;bottom:-2%;left:0;object-fit:fill}
.weather-with-sun{position:relative;display:block;width:100%;height:100%;line-height:1}
.weather-with-sun img.sun-badge{position:absolute;width:52%;height:52%;top:-12%;right:-10%}
.moon-cloud{position:relative;width:1em;height:1em;display:inline-block;line-height:1}
.moon-cloud span{position:absolute}
.moon-cloud span:first-child{font-size:.83em;top:0;left:0}
.moon-cloud span:last-child{right:0;bottom:0;font-size:.55em}
.moon-cloud.larger-cloud span:last-child{font-size:.78em}
.day-periods{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:12px}
.day-period,.day-card{background:linear-gradient(145deg,#2e5d98,#244775);
    border:1px solid #6e91bd;color:#fff;text-align:center}
.day-period{display:flex;flex-direction:column;align-items:center;gap:7px;padding:11px 2px;
    border-radius:14px}
.day-period strong{font-size:clamp(10px,3.1vw,15px)}
.day-period .period-date{font-size:.76rem;color:#dbeaff}
.day-period .weather-icon{--icon-size:clamp(28px,9vw,42px)}
.day-period .period-temperature,.day-period .period-feel{font-size:.86rem;line-height:1.35;color:#e2e8fa}
.day-period .period-temperature b{display:block;color:#fff;font-size:1.12rem;font-variant-numeric:tabular-nums}
@media(max-width:520px){.day-periods{grid-template-columns:repeat(2,minmax(0,1fr))}}
.day-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.day-card{border-radius:18px;padding:13px}
.day-card b{display:block;font-size:16px}.day-card strong{display:block;font-size:22px;margin-top:7px}
.temperature-map{max-width:900px;margin:auto;overflow:auto;max-height:72vh;overscroll-behavior:contain}
.temperature-map img{display:block;max-width:none;height:auto}
.temperature-map.is-fit{max-height:none;overflow:visible}
.temperature-map.is-fit img{max-height:72vh;object-fit:contain}
.forecast-day{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));align-items:center;
    background:linear-gradient(115deg,#153b78,#12274b);color:white;border:1px solid #648cc189;
    border-radius:16px;padding:12px;margin-bottom:6px;text-align:center;font-size:14px;gap:8px}
.forecast-day > div:not(:first-child){border-left:1px solid #aac8ef55;padding-left:6px}
.forecast-day .mobile-metric{display:none}
@media(max-width:600px){
    .forecast-day{grid-template-columns:.74fr 1.13fr .99fr .89fr 1.08fr 1.27fr;
        gap:0;padding:9px 4px;min-height:56px;font-size:clamp(9px,2.9vw,13px);
        -webkit-text-size-adjust:none;text-size-adjust:none;font-variant-numeric:tabular-nums}
    .forecast-day > div{padding:0 2px;line-height:1.25;overflow-wrap:normal}
    .forecast-day > div:not(:first-child){padding-left:2px}
    .forecast-day > div:nth-child(2){white-space:normal}
    .forecast-day .weather-icon{--icon-size:clamp(15px,4.2vw,22px)}
    .forecast-day > div:nth-child(3){font-weight:750}
    .forecast-day > div:nth-child(n+3){white-space:nowrap}
    .forecast-day > div:nth-child(2):last-child{grid-column:span 5;white-space:normal}
}
.risk{background:rgba(120,145,165,.07);border:1px solid rgba(135,153,176,.22);border-radius:17px;padding:16px 17px;margin:0 0 11px}
.risk .top{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.risk .name{font-weight:800;font-size:17px}
.risk .desc{font-size:13px;opacity:.82;margin-top:9px;line-height:1.5}
.risk .times{font-size:12px;opacity:.84;margin-top:9px}
.pill{display:inline-block;border-radius:100px;padding:5px 11px;font-weight:800;font-size:11px;white-space:nowrap}
.pill-none{background:#2f9c7830;color:#46b994}.pill-low{background:#62a7e52b;color:#62a7e5}
.pill-mid{background:#d6a22d30;color:#d9a53b}.pill-high{background:#e16a3630;color:#f38a58}
.pill-extreme{background:#d44e6430;color:#f47d91}
.mini{border:1px solid rgba(135,153,176,.25);border-radius:15px;padding:15px 14px;background:rgba(125,144,166,.06);min-height:108px}
.mini .label{font-size:12px;opacity:.72}.mini .value{font-size:clamp(21px,4vw,28px);font-weight:850;margin:7px 0 3px}.mini .hint{font-size:11px;opacity:.65}
.section{font-weight:800;font-size:19px;margin:19px 0 12px}
.note{font-size:12px;opacity:.75;line-height:1.6}
@media(max-width:650px), (max-width:950px) and (pointer:coarse){
    [data-testid="stMainBlockContainer"],.block-container{padding:2.3rem 10px 2rem!important}
    .hero{padding:27px clamp(15px,5.6vw,22px) 20px}
    .day-cards{grid-template-columns:1fr}
    .risk{padding:13px}.risk .name{font-size:15px}.mini{padding:12px;min-height:99px}
}

.st-key-bulletin_card {
    container-type: inline-size;
    padding: 16px;
    background: linear-gradient(155deg, #fff0d5 0%, #f6e2bf 45%, #ead1a7 100%);
    border: 1px solid #d5ae70;
    border-radius: 22px;
    box-shadow: 0 10px 26px #3a291a38;
    overflow: hidden;
}
.st-key-bulletin_card .bulletin-title {
    color: #000;
    text-align: center;
    font-weight: 800;
    font-size: clamp(10px, 4.3vw, 24px);
    font-size: min(5cqi, 24px);
    white-space: nowrap;
    line-height: 1.3;
}
/* Clear the Streamlit editor wrappers as well as the native input. */
.st-key-bulletin_card .bulletin-body {
    margin-top: 1.58em;
    color: #000;
    text-align: left;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 16px;
    line-height: 1.58;
}

.st-key-day_view_controls [data-testid="stHorizontalBlock"] {flex-wrap: nowrap}
.st-key-day_view_controls [data-testid="stColumn"] {min-width: 0; flex-shrink: 1}
.st-key-day_view_controls [data-testid="stColumn"]:last-child {flex: 0 0 max-content}
.st-key-day_view_controls button {white-space: nowrap}
@media (max-width: 520px) {
    .st-key-day_view_controls [data-testid="stHorizontalBlock"] {gap: .5rem}
    .st-key-day_view_controls [data-testid="stColumn"]:first-child {flex: 1 1 0; width: auto}
    .st-key-day_view_controls [data-testid="stColumn"]:last-child {width: auto}
    .st-key-day_view_controls button {padding-inline: .5rem}
}
</style>
'''
LIGHT_THEME_CSS = '''
<style>
[data-testid="stAppViewContainer"] {
    background: #f5f8fc;
    color: #17283e;
    color-scheme: light;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stHeading"],
    [data-testid="stWidgetLabel"], [data-testid="stSpinner"], [data-testid="stSlider"],
    [data-testid="stMetricLabel"], [data-testid="stMetricValue"]) {
    color: #17283e;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stHeading"],
    [data-testid="stWidgetLabel"], [data-testid="stSpinner"]) > :is(p, h1, h2, h3, h4, ol, ul, blockquote) {
    color: inherit;
}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
    color: #46576c;
    opacity: 1;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"]) a {
    color: #174e90;
    text-decoration: underline;
}
[data-testid="stMain"] [data-baseweb="tab"] {color: #17283e}
[data-testid="stMain"] [data-baseweb="tab"] p {color: inherit}
[data-testid="stMain"] [data-baseweb="tab"][aria-selected="true"] {color: #a32d43}
[data-testid="stMain"] [data-baseweb="tab-list"] {background: #f5f8fc}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button, [data-baseweb="select"] > div) {
    background: #fff;
    color: #17283e;
    border-color: #8398b0;
}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button, [data-baseweb="select"]) :is(p, svg, input) {
    color: inherit;
}
[data-testid="stMain"] [data-testid="stSegmentedControl"] button:is([aria-checked="true"], [aria-pressed="true"]) {
    background: #dceafe;
    color: #173a68;
    border-color: #4774aa;
}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button):hover {
    color: #173a68;
    border-color: #4774aa;
    background: #e6effc;
}
[data-testid="stMain"] [data-testid="stSlider"] [role="slider"] {
    color: #17283e;
}
[data-testid="stAlert"] {--alert-text: #173f68; --alert-background: #dfedfb}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {
    --alert-text: #16533c; --alert-background: #dff3e8;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) {
    --alert-text: #60430b; --alert-background: #fff0cd;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]) {
    --alert-text: #862439; --alert-background: #fbe4e9;
}
[data-testid="stAlert"] [data-baseweb="notification"] {
    color: var(--alert-text);
    background-color: var(--alert-background);
}
[data-testid="stMain"] [data-testid="stAlert"] :is([data-testid="stMarkdownContainer"], p, svg) {
    color: var(--alert-text);
}
[data-testid="stMain"] .risk, [data-testid="stMain"] .mini {
    background: #fff;
    border-color: #b6c4d5;
}
.pill-none{color:#17624b}.pill-low{color:#184e7c}.pill-mid{color:#735211}
.pill-high{color:#8e391b}.pill-extreme{color:#992e48}

/* Streamlit's segmented control can render as a button group. */
.st-key-day_view_controls .st-key-horizon :is(button, [role="radio"], [role="checkbox"]),
.st-key-day_view_controls :is([data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]) {
    color: #17283e !important;
    background: #fff !important;
    border-color: #8398b0 !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]) :is(p, span) {
    color: inherit !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is([aria-pressed="true"], [aria-checked="true"], [aria-selected="true"],
        [data-testid="stBaseButton-pillsActive"], [data-testid="stBaseButton-segmented_controlActive"]) {
    color: #173a68 !important;
    background: #dceafe !important;
    border-color: #4774aa !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]):focus-visible {
    outline: 2px solid #174e90;
    outline-offset: -2px;
}
[data-testid="stMain"] :is([data-testid="stAlertContentWarning"], [data-testid="stAlertContentError"]) {
    color: var(--alert-text, #60430b) !important;
    background-color: var(--alert-background, #fff0cd);
}
[data-testid="stMain"] [data-testid="stAlert"] :is(
    [data-baseweb="notification"], [data-testid="stAlertContainer"], [role="alert"]
) {
    color: var(--alert-text) !important;
    background-color: var(--alert-background) !important;
}
[data-testid="stMain"] [data-testid="stAlert"] :is(p, strong, b, span, svg, a) {
    color: var(--alert-text) !important;
    opacity: 1;
}
</style>
'''

st.set_page_config(page_title='Météo Alertes | Belgique',page_icon='⚠️',layout='wide')
if 'light_background' not in st.session_state:
    st.session_state.light_background = False
st.markdown(CSS + (LIGHT_THEME_CSS if st.session_state.light_background else ''), unsafe_allow_html=True)


def toggle_background():
    st.session_state.light_background = not st.session_state.light_background


def make_public_bulletin(alerts, start, end, locality_label):
    levels = {
        key: max(
            (event['level'] for event in events
             if event['start'] < end and event['end'] > start),
            default=0,
        )
        for key, events in alerts.items()
    }
    air, ground = levels.get('gel', 0), levels.get('gel_sol', 0)
    sentences = []
    if air and air == ground:
        sentences.append(f'un risque de gel {FROST_LEVELS[air].lower()} dans l’air et au sol.')
    elif air or ground:
        frost = [
            f'un risque de gel {FROST_LEVELS[level].lower()} {label}'
            for level, label in ((air, 'dans l’air'), (ground, 'au sol'))
            if level
        ]
        sentences.append(' et '.join(frost) + '.')

    for key, sentence in PUBLIC_RISKS.items():
        if levels.get(key, 0):
            sentences.append(sentence.replace(' également', '') if not sentences else sentence)
    if not sentences:
        return None

    hours = round((end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 3600)
    intro = f'Sur les prochaines {hours} heures, '
    if air or ground:
        intro += 'les modèles indiquent '
    else:
        sentences[0] = sentences[0][0].lower() + sentences[0][1:]

    precaution = 'La prudence est de mise lors des déplacements'
    if levels.get('verglas') and levels.get('brouillard'):
        precaution += ', en particulier là où la visibilité diminue et où la chaussée est humide'
    elif levels.get('brouillard'):
        precaution += ', en particulier là où la visibilité diminue'
    elif levels.get('verglas'):
        precaution += ', en particulier là où la chaussée est humide'

    return '\n'.join([
        '⚠️ BULLETIN D’AVERTISSEMENTS ⚠️',
        '',
        f'📍 {locality_label}',
        '',
        intro + ' '.join(sentences),
        '',
        precaution + '.',
    ])


def number(x):
    if isinstance(x,dict):x=x.get('value')
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (TypeError,ValueError):return None


@st.cache_data(ttl=600,show_spinner=False)
def open_model(endpoint, model, latitude, longitude):
    url=f'https://api.open-meteo.com/v1/{endpoint}'
    base={'latitude':latitude,'longitude':longitude,'timezone':'Europe/Brussels','timeformat':'unixtime','forecast_days':8,
          'models':model,'wind_speed_unit':'kmh','temperature_unit':'celsius','precipitation_unit':'mm'}
    # Reduce fields progressively: not every model supports every variable.
    groups=[list(PARAMS),[x for x in PARAMS if x not in ('cloud_cover_mid','cloud_cover_high')],
            [x for x in PARAMS if x not in ('visibility','dew_point_2m','cloud_cover_low','cloud_cover_mid','cloud_cover_high')],
            ['temperature_2m','apparent_temperature','sunshine_duration','is_day','relative_humidity_2m','precipitation','rain','snowfall','wind_speed_10m','wind_gusts_10m','weather_code','cloud_cover'],
            ['temperature_2m','precipitation','wind_gusts_10m']]
    reasons=[]
    for group in groups:
        try:
            response=requests.get(url,params={**base,'hourly':','.join(group)},timeout=10)
            data=response.json()
            if response.status_code!=200 or data.get('error'):
                reasons.append(str(data.get('reason',f'HTTP {response.status_code}'))[:130]);continue
            hourly=data.get('hourly') or {}
            dates=hourly.get('time') or []
            if not dates:reasons.append('Aucune prévision horaire');continue
            timestamps = pd.to_datetime(dates, unit='s', utc=True, errors='coerce').tz_convert(TZ)
            df=pd.DataFrame({'time':timestamps})
            for api,field in PARAMS.items():
                values=hourly.get(api)
                df[field]=pd.to_numeric(pd.Series(values),errors='coerce') if isinstance(values,list) and len(values)==len(dates) else float('nan')
            return df.dropna(subset=['time']).sort_values('time').reset_index(drop=True)
        except (requests.RequestException,ValueError,TypeError) as exc:reasons.append(str(exc)[:130])
    raise ValueError(' / '.join(dict.fromkeys(reasons))[:260])


def subset(df,start,end):
    return df.loc[(df.time>=start)&(df.time<end)].copy().reset_index(drop=True)


def series(df,key):
    if key not in df:return pd.Series(dtype=float)
    return pd.to_numeric(df[key],errors='coerce').dropna()


def aggregate(datasets, key, op, hours):
    """Calcule une valeur par modèle, en ignorant les données manquantes."""
    vals = []
    for name, df in datasets.items():
        s = series(df, key)
        if s.empty:
            continue
        if op == 'min':
            value = s.min()
        elif op == 'max':
            value = s.max()
        elif op == 'sum':
            if len(s) != hours:
                continue
            value = s.clip(lower=0).sum()
        else:
            raise ValueError(f'Opération non reconnue : {op}')
        value = number(value)
        if value is not None:
            vals.append((name, value))
    return vals


def choose_aggregate(datasets, key, op, method, hours):
    vals = aggregate(datasets, key, op, hours)
    if not vals:
        return None, 0
    values = [value for _, value in vals]
    if method == 'Prudente':
        result = min(values) if op == 'min' else max(values)
    else:
        result = sum(values) / len(values)
    return float(result), len(values)


def event_from_frame(df):
    """Hourly heuristic levels. No claims of observed ice/visibility when unmeasured."""
    x=df.copy()
    for col in PARAMS.values():
        if col not in x:x[col]=float('nan')
    temp=pd.to_numeric(x.temp,errors='coerce')
    rain=pd.to_numeric(x.rain,errors='coerce')
    snow=pd.to_numeric(x.snow,errors='coerce')
    gust=pd.to_numeric(x.gust,errors='coerce')
    rh=pd.to_numeric(x.rh,errors='coerce')
    codes=pd.to_numeric(x.code,errors='coerce')
    result = {key: pd.Series(0, index=x.index, dtype=int) for key, _, _ in EVENTS if key != 'pluie'}
    for key, temperatures in [('gel', temp), ('gel_sol', pd.to_numeric(x.ground, errors='coerce'))]:
        result[key] = pd.Series(0, index=x.index, dtype=int)
        for level, threshold in enumerate((0, -5, -10, -15), start=1):
            result[key] = result[key].mask(temperatures <= threshold, level)
    # Proxy: low air temp + moisture/precipitation; not a measurement of road ice.
    wet=(rain.fillna(0)>0.05) | (rh>=92)
    result['verglas']=pd.Series(0,index=x.index,dtype=int).mask((temp<=1)&wet,1).mask((temp<=0)&wet,2).mask((temp<=-2)&(rain.fillna(0)>0.05),3).mask(codes.isin([56,57,66,67]),3)
    result['neige']=pd.Series(0,index=x.index,dtype=int).mask(snow>0,1).mask(snow>=0.5,2).mask(snow>=2,3).mask(snow>=5,4)
    result['vent']=pd.Series(0,index=x.index,dtype=int).mask(gust>=60,1).mask(gust>=75,2).mask(gust>=90,3).mask(gust>=110,4)
    result['orage']=pd.Series(0,index=x.index,dtype=int).mask(codes.isin([95,96,97,99]),2).mask(codes.isin([96,97,99]),3)
    result['brouillard'] = fog_levels(x)
    return result


def segments(df,level_series):
    active=[]
    for i,v in enumerate(level_series):
        if int(v)>0:active.append(i)
    if not active:return []
    groups=[[active[0]]]
    for i in active[1:]:
        dt=(df.time.iloc[i]-df.time.iloc[groups[-1][-1]]).total_seconds()
        if i==groups[-1][-1]+1 and dt<=5400:groups[-1].append(i)
        else:groups.append([i])
    out=[]
    for g in groups:
        peak=max(int(level_series.iloc[i]) for i in g)
        best=next(i for i in g if int(level_series.iloc[i])==peak)
        out.append({'start':df.time.iloc[g[0]],'end':df.time.iloc[g[-1]]+pd.Timedelta(hours=1),
                    'peak_time':df.time.iloc[best],'level':peak})
    return out


def heavy_rain_input(frame):
    liquid = frame['liquid'] + frame['showers']
    total_without_snow = frame['rain'].where(frame['snow'].eq(0))
    return liquid.where(liquid.notna(), total_without_snow).clip(lower=0)


def heavy_rain_levels(frame):
    # Cumuls liquides sur des heures consécutives et documentées.
    hourly = heavy_rain_input(frame).set_axis(pd.DatetimeIndex(frame.time)).asfreq('h')
    accumulations = [hourly, hourly.rolling(6, min_periods=6).sum(), hourly.rolling(24, min_periods=24).sum()]
    levels = pd.Series(0, index=hourly.index, dtype=int)
    for level, thresholds in enumerate(RAIN_THRESHOLDS, 1):
        checks = [data.gt(limit) if level == 3 else data.ge(limit)
                  for data, limit in zip(accumulations, thresholds)]
        exceeds = pd.concat(checks, axis=1)
        levels = levels.mask(exceeds.any(axis=1), level)
    return levels.reindex(frame.time).set_axis(frame.index)


def analyze(datasets, rain_datasets):
    events={k:[] for k,_,_ in EVENTS}
    for model,df in datasets.items():
        lv=event_from_frame(df)
        for key, levels in lv.items():
            for item in segments(df, levels):
                events[key].append({'model': model, **item})
    for model, frame in rain_datasets.items():
        # Open-Meteo horodate les cumuls à la fin de chaque heure.
        intervals = frame.assign(time=frame.time - pd.Timedelta(hours=1))
        for item in segments(intervals, heavy_rain_levels(frame)):
            events['pluie'].append({'model': model, **item})
    return events


def level_name(key, level):
    return (FROST_LEVELS if key in FROST_KEYS else LEVELS)[level]


def badge(key, level):
    label = level_name(key, level)
    klass=['none','low','mid','high','extreme'][level]
    return f'<span class="pill pill-{klass}">{label}</span>'


def short_time(t):return pd.Timestamp(t).strftime('%d/%m %Hh')


def card(key,emoji,title,items,available):
    if not items:
        label='Données insuffisantes' if not available else 'Aucun signal détecté'
        st.markdown(f'<div class="risk"><div class="top"><span class="name">{emoji} {title}</span>{badge(key, 0)}</div><div class="desc">{label} sur la période sélectionnée.</div></div>',unsafe_allow_html=True)
        return
    peak=max(items,key=lambda v:v['level'])
    start=min(i['start'] for i in items);end=max(i['end'] for i in items)
    names=sorted(set(i['model'] for i in items))
    desc={'gel':'Température de l’air à 2 m. ' + FROST_CRITERIA,
          'gel_sol':'Température de surface du sol. ' + FROST_CRITERIA,
          'verglas':'Risque indicatif de surfaces glissantes ; pas une prévision directe de température de chaussée.',
          'neige':'Chutes de neige prévues par au moins un modèle.',
          'vent':'Rafales pouvant devenir dangereuses.',
          'pluie':'Seuil local atteint à partir de 20 mm en 1 h ou 6 h, ou 25 mm en 24 h.',
          'orage':'Signal orageux basé sur les codes météo disponibles ; pas une analyse CAPE/CIN.',
          'brouillard':'Visibilité prévue si disponible ; sinon signal indicatif basé sur humidité, point de rosée et nuages bas.'}[key]
    st.markdown(f'''<div class="risk"><div class="top"><span class="name">{emoji} {title}</span>{badge(key, peak['level'])}</div>
    <div class="times">🕒 Début : <b>{short_time(start)}</b> &nbsp;·&nbsp; Pic : <b>{short_time(peak['peak_time'])}</b> &nbsp;·&nbsp; Fin : <b>{short_time(end)}</b></div>
    <div class="desc">{html.escape(desc)}<br>Modèles signalant le risque : {html.escape(', '.join(names))}.</div></div>''',unsafe_allow_html=True)


def mini(label,value,hint):
    st.markdown(f'<div class="mini"><div class="label">{html.escape(label)}</div><div class="value">{html.escape(value)}</div><div class="hint">{html.escape(hint)}</div></div>',unsafe_allow_html=True)


def locality_suggestions(query):
    query = query.strip()
    if len(query) < 2 or len(query) > 100:
        return []
    try:
        return [
            (' · '.join(filter(None, (place.name, place.municipality, place.province))), place)
            for place in search_localities(query)
        ]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        st.warning('Recherche de localités temporairement indisponible.')
        return []


hero = st.empty()
(
    day_tab, forecast_tab, summary_tab, graphs_tab, live_tab, radar_tab,
    public_tab, vigilance_tab, irm_tab,
) = st.tabs(
    ['🏠 Jour', 'Prévisions', '🗓️ Résumé 7j', '📈 Graphiques',
     'En direct', 'Radar pluie', 'Avertissements', 'Vigilance locale', 'Alertes IRM']
)

day_content = day_tab.empty()
day_alerts = day_tab.container()
day_controls = day_tab.container()
with day_controls:
    locality = st_searchbox(
        locality_suggestions, label='Localité en Belgique',
        placeholder='Ex. Namur ou 5000', debounce=350, edit_after_submit='option',
        default_options=[('Frasnes-lez-Gosselies · Hainaut', DEFAULT_LOCALITY)],
        key='locality_autocomplete',
    ) or DEFAULT_LOCALITY
    with st.container(key='day_view_controls'):
        horizon_column, background_column = st.columns([3, 1], vertical_alignment='bottom')
        with horizon_column:
            horizon = st.segmented_control(
                'Période de vigilance et des avertissements', ['24 heures', '48 heures'], default='24 heures', key='horizon',
                format_func=lambda value: value.replace('heures', 'h'),
            )
        with background_column:
            st.button(
                'Fond sombre' if st.session_state.light_background else 'Fond clair',
                key='background_toggle', on_click=toggle_background,
            )
latitude, longitude = locality.latitude, locality.longitude

now = pd.Timestamp.now(tz=TZ)
start = now.tz_convert('UTC').floor('h').tz_convert(TZ)
hours = 24 if horizon == '24 heures' else 48
end = start + pd.Timedelta(hours=hours)
all_datasets = {}
with st.spinner('Analyse des prévisions en cours…'):
    for name, (endpoint, model) in MODELS.items():
        try:
            frame = open_model(endpoint, model, latitude, longitude)
            if frame['temp'].notna().any():
                all_datasets[name] = frame
        except (ValueError, requests.RequestException, TypeError):
            continue

def use_nearby_sky(observation, conditions):
    # Overcast at a neighbouring station may be a different cloud field.
    if observation and observation[0] == 3:
        cloud = conditions.get('cloud', float('nan'))
        if cloud < 70 or (pd.isna(cloud) and conditions.get('code') in (0, 1, 2)):
            return None
    return observation


def render_live_hero(current_time):
    current_hour = current_time.tz_convert('UTC').floor('h').tz_convert(TZ)
    hour_index = pd.DatetimeIndex([current_hour])
    next_hour = current_hour + pd.Timedelta(hours=1)
    sky_hour = current_hour
    sky = ensemble([all_datasets[name] for name in CONDITION_MODELS if name in all_datasets],
                   pd.DatetimeIndex([current_hour, next_hour]))
    conditions = sky.loc[sky_hour]
    has_sky_data = pd.notna(conditions.get('code')) or pd.notna(conditions.get('cloud'))
    if not has_sky_data:
        sky_hour = next_hour
        conditions = sky.loc[sky_hour]
    reports = belgian_reports()
    is_reves_area = locality.name.casefold() in {'rèves', 'frasnes-lez-gosselies', 'les bons villers'}
    sunrise, sunset = daylight_times(latitude, longitude, current_time)
    sky_sunrise, sky_sunset = daylight_times(*REVES_COORDINATES, current_time) if is_reves_area else (sunrise, sunset)
    sky_night = not sky_sunrise <= current_time < sky_sunset

    def best_sky(observation):
        if observation and observation[0] is not None and observation[0] > 3:
            return observation
        satellite = satellite_sky(latitude, longitude, current_time, night=sky_night)
        selected = satellite or use_nearby_sky(observation, conditions)
        cloud = conditions.get('cloud', float('nan'))
        if sky_night and selected and selected[0] in (0, 1, 2, 3) and pd.notna(cloud):
            code, label = day_cloud_condition(cloud)
            if label == 'Couvert' and (selected[0] < 3 or selected[1] == 'Très nuageux'):
                return code, label, 'Estimation des modèles locaux'
        if not sky_night and pd.notna(cloud):
            code, label = day_cloud_condition(cloud)
            if satellite:
                if satellite[0] >= 2 or code < 2:
                    return satellite
            elif not observation or observation[0] not in (0, 1, 2, 3):
                return selected
            return code, label, 'Estimation des modèles locaux'
        if selected and selected[0] in (0, 1):
            if cloud >= 70:
                label = 'Couvert' if cloud >= 90 else 'Très nuageux'
                return 3, label, 'Estimation des modèles locaux'
            if cloud >= 40 or (pd.isna(cloud) and conditions.get('code') in (2, 3)):
                return 2, 'Partiellement nuageux', 'Estimation des modèles locaux'
            if satellite and observation and observation[0] in (2, 3):
                return 2, 'Partiellement nuageux', 'Satellite et observation voisine'
        return selected

    reves_observation = None
    if is_reves_area:
        reves_observation = nearby_observation(
            [report for report in reports if report.get('icaoId') == 'EBCI'],
            *REVES_COORDINATES, current_time, include_distance=False,
        )
        reves_observation = best_sky(reves_observation)
        reves_sky = reves_banner_sky(reves_observation, current_time, sky_hour, conditions)
        observation = None
    else:
        reves_sky = None
        observation = best_sky(nearby_observation(reports, latitude, longitude, current_time))
    reading = reves_reading() if is_reves_area else None
    measured = None
    if reading and pd.Timedelta(minutes=-2) <= current_time - reading[0] <= pd.Timedelta(minutes=30):
        measured_at, temp, feel, feel_source, humidity = reading
        if feel is None:
            feel, _ = charleroi_feel(reports, temp, humidity, measured_at, current_time)
        measured = measured_at, temp, feel, feel_source, ''
    if not measured:
        measured = closest_temperature(network_readings(), reports, latitude, longitude, current_time)

    if measured:
        measured_at, temp, feel, feel_source, station = measured
        heading = f'Relevé du {measured_at.tz_convert(TZ):%d/%m à %H:%M}'
        if station:
            heading = f'{station} · {heading}'
        if feel is None:
            estimated = ensemble([all_datasets[name] for name in OPENING_MODELS if name in all_datasets],
                                 hour_index).iloc[0]
            feel = estimated.get('feel', float('nan'))
            if pd.notna(feel):
                feel_source = 'Estimation locale des modèles'
        values = {'temp': temp, 'feel': feel, 'feel_source': feel_source}
    else:
        heading = f'Estimation locale · {current_hour:%d/%m à %H:%M}'
        values = ensemble([all_datasets[name] for name in OPENING_MODELS if name in all_datasets],
                          hour_index).iloc[0]
    icon = render_forecast_hero(st, locality.name, heading, values, conditions, observation, sky_hour,
                         reves_sky=reves_sky, night=not sunrise <= current_time < sunset,
                         background=sky_background(current_time, sunrise, sunset))

    sky_observation = reves_observation if is_reves_area else observation
    return icon if sky_observation and sky_observation[0] is not None else None


first_day = now.normalize()
days = pd.date_range(first_day, periods=7, freq='D')
week_index = pd.date_range(first_day, first_day + pd.DateOffset(days=7), freq='h')
weekly_frames = [all_datasets[name] for name in WEEKLY_MODELS if name in all_datasets]
week = ensemble(weekly_frames, week_index)
_, forecast_fog = confirmed_fog_hours(weekly_frames, start)
datasets = {}
rain_datasets = {}
for name in VIGILANCE_MODELS:
    if name not in all_datasets:
        continue
    frame = all_datasets[name]
    rain_window = frame.loc[(frame.time > start) & (frame.time <= end)].copy()
    if not rain_window.empty:
        rain_datasets[name] = rain_window
    window = subset(frame, start, end)
    if window['temp'].notna().any():
        datasets[name] = window
mode = 'Prudente'
alerts = analyze(datasets, rain_datasets)
peaks = {key: max((item['level'] for item in alerts[key]), default=0) for key, _, _ in EVENTS}
max_level = max(peaks.values(), default=0)
@st.fragment(run_every=60)
def render_live_day():
    current_time = pd.Timestamp.now(tz=TZ)
    with hero.container():
        observed_icon = render_live_hero(current_time)
    with day_content.container():
        render_day(week, current_time, latitude, longitude, observed_icon, weekly_frames)


render_live_day()

with day_alerts:
    st.markdown(f'**{len(datasets)} source(s) active(s)** · Mis à jour à {now.strftime("%H:%M")} · Analyse sur {24 if horizon=="24 heures" else 48} h')
    if max_level:
        risks = ' · '.join(
            f'{label} ({level_name(key, peaks[key]).lower()})'
            for key, _, label in sorted(EVENTS, key=lambda event: -peaks[event[0]]) if peaks[key]
        )
        banner = st.error if max_level >= 3 else st.warning
        banner(f'⚠️ **Risques à surveiller** : {risks}')
    elif datasets:
        st.success('✅ Aucun signal de danger détecté dans les paramètres actuellement disponibles.')
    else:
        st.info('Données insuffisantes pour évaluer la vigilance locale.')

@st.fragment(run_every=60)
def render_live_media():
    minute = int(pd.Timestamp.now(tz=TZ).timestamp()) // 60
    st.subheader('Températures mesurées en Belgique')
    zoom = st.select_slider('Zoom de la carte', options=[100, 125, 150, 200, 250, 300],
                            value=100, format_func=lambda value: f'{value} %', key='temperature_zoom')
    map_class = 'temperature-map is-fit' if zoom == 100 else 'temperature-map'
    st.markdown(
        f'<div class="{map_class}" tabindex="0" role="region" aria-label="Carte des températures">'
        f'<img src="{TEMPERATURE_MAP}?minute={minute}" alt="Températures mesurées en Belgique" '
        f'loading="lazy" style="width:{zoom}%"></div>',
        unsafe_allow_html=True,
    )
    st.subheader('Webcam de Rèves')
    st.markdown(
        f'<img src="{REVES_WEBCAM}?minute={minute}" alt="Webcam de Rèves" loading="lazy" '
        'style="display:block;width:100%;max-width:900px;height:auto;margin:auto">',
        unsafe_allow_html=True,
    )
    st.caption('[Carte des températures](https://meteo-be.net/en/map-temperatures-in-belgium) · '
               '[Webcam de Rèves](https://reves.meteo-be.net/) · Meteo-BE.net / BMCB')


with live_tab:
    render_live_media()

with forecast_tab:
    try:
        forecast_text = Path(__file__).with_name('previsions.txt').read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        forecast_text = ''
    if forecast_text:
        escaped_forecast = html.escape(forecast_text).replace('\n', '&#10;')
        st.markdown(
            '<div style="white-space: pre-wrap; overflow-wrap: anywhere;">'
            f'{escaped_forecast}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.info('Aucun bulletin publié pour le moment.')

with summary_tab:
    render_summary(week, days, latitude, longitude, forecast_fog)

with graphs_tab:
    render_charts(week.iloc[:-1], days)

with radar_tab:
    radar_query = urlencode({
        'type': 'map',
        'location': 'coordinates',
        'lat': latitude,
        'lon': longitude,
        'zoom': 8,
        'overlay': 'radar',
        'level': 'surface',
        'marker': 'true',
    })
    iframe(f'{WINDY_EMBED_URL}?{radar_query}', height=600)

with vigilance_tab:
    st.markdown('<div class="section">Vue d’ensemble</div>',unsafe_allow_html=True)
    min_temp,n_temp=choose_aggregate(datasets,'temp','min',mode,hours)
    gust,n_gust=choose_aggregate(datasets,'gust','max',mode,hours)
    rain,n_rain=choose_aggregate(datasets,'rain','sum',mode,hours)
    max_snow,n_snow=choose_aggregate(datasets,'snow','sum',mode,hours)
    c1,c2=st.columns(2)
    with c1:mini('🌡️ Minimum (modèles actifs)',f'{min_temp:.1f} °C' if min_temp is not None else '—',f'{n_temp} modèle(s) · {mode.lower()}')
    with c2:mini('💨 Rafales maximales',f'{gust:.0f} km/h' if gust is not None else '—',f'{n_gust} modèle(s)')
    c3,c4=st.columns(2)
    with c3:mini('🌧️ Cumul de précipitations',f'{rain:.1f} mm' if rain is not None else '—',f'{n_rain} modèle(s)')
    with c4:mini('🌨️ Cumul neige (indicatif)',f'{max_snow:.1f} cm' if max_snow is not None else '—',f'{n_snow} modèle(s)')
    st.caption('Les cumuls utilisent les modèles qui disposent de toutes les échéances de la période.')

    st.markdown('<div class="section">Avertissements prioritaires</div>',unsafe_allow_html=True)
    ordered=sorted(EVENTS,key=lambda item:max((i['level'] for i in alerts[item[0]]),default=0),reverse=True)
    for key,emoji,title in ordered:
        available={'gel':'temp','gel_sol':'ground','verglas':'temp','neige':'snow','vent':'gust','pluie':'rain','orage':'code','brouillard':'visibility'}[key]
        has_data=any(not series(df,available).empty for df in datasets.values())
        if key == 'pluie':
            has_data = any(not heavy_rain_input(df).dropna().empty for df in rain_datasets.values())
        if key=='brouillard':
            has_data=has_data or any(all(not series(df,c).empty for c in ('rh','dew','lowcloud')) for df in datasets.values())
        card(key,emoji,title,alerts[key],has_data)

with irm_tab:
    st.markdown('[Consulter les avertissements officiels de l’IRM](https://www.meteo.be/fr/meteo/avertissements)')
    st.caption(f'Source · IRM via MeteoAlarm · niveau maximal sur la période sélectionnée ({hours} h)')
    try:
        feed = official_feed()
        warnings_by_zone = {zone: current_warnings(entries, now, end, TZ) for zone, entries in feed.items()}
    except (requests.RequestException, ParseError, ValueError):
        warnings_by_zone = None
        st.warning('Le flux officiel est temporairement indisponible. Consulte le site de l’IRM.')
    overview = []
    for zone in ZONES.values():
        if warnings_by_zone is None:
            indicator = '⚪ Indisponible'
        else:
            color = max((warning['Code'] for warning in warnings_by_zone[zone]),
                        key=IRM_COLORS.index, default='Vert')
            indicator = f'{COLOR_INDICATORS[color]} {color}'
        overview.append({'Zone': zone, 'Vigilance': indicator})
    st.dataframe(pd.DataFrame(overview), hide_index=True, use_container_width=True, height=390)
    zones = list(ZONES.values())
    if st.session_state.get('irm_locality') != locality:
        st.session_state.irm_locality = locality
        st.session_state.irm_selection_revision = st.session_state.get('irm_selection_revision', 0) + 1
    default_zone = zones.index(locality.irm_zone) if locality.irm_zone in zones else None
    zone = st.selectbox('Zone à consulter', zones, index=default_zone,
                        key=f'irm_zone_{st.session_state.irm_selection_revision}')
    if warnings_by_zone is not None and zone is not None:
        warnings = warnings_by_zone[zone]
        if warnings:
            details = pd.DataFrame(warnings)
            details['Code'] = details['Code'].map(lambda color: f'{COLOR_INDICATORS[color]} {color}')
            st.dataframe(details, hide_index=True, use_container_width=True)
        else:
            st.info(f'{zone} · Aucun avertissement signalé sur la période.')

with public_tab:
    st.subheader('Bulletin d’avertissements')
    if locality.irm_zone:
        st.caption(f'Zone IRM de la localité · {locality.irm_zone}')
    st.caption('Vigilance locale calculée à partir des modèles.')
    public_text = make_public_bulletin(alerts, start, end, locality.name)
    if not any(not frame.empty for frame in datasets.values()):
        st.info('Données insuffisantes pour préparer le bulletin.')
    elif public_text is None:
        st.info('Aucun risque détecté sur la période avec les données disponibles.')
    else:
        title, rest = public_text.split('\n\n', 1)
        place, body = rest.split('\n\n', 1)
        with st.container(key='bulletin_card'):
            st.markdown(
                f'<div class="bulletin-title">{html.escape(title)}</div>'
                f'<div class="bulletin-body">{html.escape(place)}<br><br>{html.escape(body)}</div>',
                unsafe_allow_html=True,
            )
        st.download_button('Télécharger le bulletin public (.txt)', data=public_text,
                           file_name='bulletin_avertissements.txt', mime='text/plain')


st.markdown('<div class="note" style="text-align:center;margin-top:30px;padding-top:17px;border-top:1px solid #8b9aad33">Données météo : Open-Meteo. Modèles selon disponibilité.<br>© 2026 David Vergucht — Tous droits réservés.<br>Outil indicatif : ne remplace pas les avertissements officiels de l’IRM.</div>',unsafe_allow_html=True)

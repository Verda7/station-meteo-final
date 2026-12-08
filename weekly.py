"""Synthèse publique et graphiques des prévisions horaires."""
import base64
import html
from math import ceil, copysign, floor, log10
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from solar_display import daylight_times, veil_icon, veiled_sky

DAYS = ('Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim')
FREEZING_CODES = (56, 57, 66, 67)
FREEZING_LABEL = 'Précipitations verglaçantes'


def ensemble(frames, index):
    data = pd.DataFrame(columns=["temp", "feel", "sun", "liquid", "rain", "wind", "gust", "code"], index=index, dtype=float)
    if frames:
        joined = pd.concat([frame.set_index('time') for frame in frames])
        numerical = joined.drop(columns=['code'])
        data = numerical.groupby(level=0).mean().reindex(index)
        # Les codes météo sont des catégories. Retenir le plus fréquent.
        codes = joined['code'].dropna()
        data['code'] = codes.groupby(level=0).agg(lambda values: values.mode().iloc[-1]).reindex(index)
        data['sources'] = joined['temp'].groupby(level=0).count().reindex(index, fill_value=0)
    return data


def weather(code, night=False):
    if pd.isna(code): return '…', 'Conditions indisponibles'
    if code == 0: return ('🌙', 'Ciel serein') if night else ('☀️', 'Ciel dégagé')
    if code in (1, 2):
        label = 'Peu nuageux' if code == 1 else 'Partiellement nuageux'
        if night:
            cloud_size = 'small-cloud' if code == 1 else 'larger-cloud'
            return (f'<span class="moon-cloud {cloud_size}" aria-hidden="true">'
                    '<span>🌙</span><span>☁️</span></span>'), label
        return '🌤️', label
    if code == 3: return '☁️', 'Couvert'
    if code <= 48: return '🌫️', 'Brouillard'
    if code in FREEZING_CODES: return '🌧️', FREEZING_LABEL
    if 71 <= code <= 77 or code in (85, 86): return '🌨️', 'Neige'
    if code >= 95: return '⛈️', 'Orage'
    return '🌧️', 'Précipitations'


def station_condition(row):
    """Applique les seuils du bandeau de Station Météo Final."""
    code = row.get('code', float('nan'))
    rain = row.get('rain', float('nan'))
    cloud = row.get('cloud', float('nan'))
    sun = row.get('sun', float('nan')) / 3600
    humidity, temp, dew, wind = (row.get(field, float('nan')) for field in ('rh', 'temp', 'dew', 'wind'))
    fog = code in (45, 48) or (humidity >= 95 and abs(temp - dew) <= 1.4 and wind <= 10)
    if fog:
        return 48 if code == 48 else 45, 'brouillard', 'Brouillard givrant' if code == 48 else 'Brume / brouillard possible'
    if code in (95, 96, 99):
        return code, 'orage', {95: 'Orage', 96: 'Orage avec grêle', 99: 'Orage violent'}[code]
    if code in FREEZING_CODES:
        return code, None, FREEZING_LABEL
    if code in (71, 73, 75, 77, 85, 86):
        return code, None, weather(code)[1]
    if code in (51, 53, 55) and not rain >= 1:
        return code, 'bruine', {51: 'Bruine faible', 53: 'Bruine', 55: 'Bruine forte'}[code]
    if rain >= 4 or code in (65, 82):
        return 65, 'pluie_forte', 'Averses fortes' if code == 82 else 'Pluie forte'
    if rain >= 1 or code in (63, 81):
        icon = 'eclaircies_pluie' if sun >= .15 or cloud < 78 else 'pluie_moderee'
        return 63, icon, 'Averses' if code == 81 else 'Pluie'
    if rain > .05 or row.get('rain_probability', float('nan')) >= 45 or code in (51, 53, 55, 61, 80):
        icon = 'eclaircies_pluie' if sun >= .15 or cloud < 78 else 'pluie_faible'
        return 61, icon, 'Averses faibles' if code == 80 else 'Pluie faible'
    if pd.notna(cloud):
        if cloud >= 70:
            return 3, 'tres_nuageux', 'Très nuageux' if cloud < 90 else 'Couvert'
        if cloud >= 40:
            return 2, 'partiellement_nuageux', 'Partiellement nuageux'
        if cloud >= 22:
            return 1, 'peu_nuageux', 'Peu nuageux'
        return 0, 'ciel_clair', 'Ciel clair'
    if code == 0:
        return 0, 'ciel_clair', 'Ciel clair'
    if code == 1:
        return 1, 'peu_nuageux', 'Peu nuageux'
    if code == 2:
        return 2, 'partiellement_nuageux', 'Partiellement nuageux'
    if code == 3:
        return 3, 'tres_nuageux', 'Couvert'
    return code, None, weather(code)[1]


@st.cache_data(show_spinner=False)
def station_icon(asset):
    path = Path(__file__).parent / 'icons' / f'{asset}.png'
    return base64.b64encode(path.read_bytes()).decode('ascii')


def measure(value, unit, precision=0):
    return '—' if pd.isna(value) else f'{value:.{precision}f}{unit}'.replace('.', ',')


def whole_degrees(value):
    if pd.isna(value):
        return '—'
    rounded = int(copysign(floor(abs(value) + 0.5), value))
    return f'{rounded} °C'


def weather_icon(symbol, label, asset=None, *, with_sun=False, faint_sun=False):
    title = html.escape(label)
    if label == FREEZING_LABEL:
        asset = 'precipitations_verglacantes'
        # Keep the banner usable if the separate PNG has not been deployed.
        symbol = (
            '<span aria-hidden="true" style="position:relative;display:inline-block;line-height:1">'
            '🌧️<span style="position:absolute;right:0;bottom:0;font-size:.48em">⚠️</span></span>'
        )
    if asset:
        try:
            artwork = station_icon(asset)
        except FileNotFoundError:
            pass
        else:
            symbol = f'<img src="data:image/png;base64,{artwork}" alt="">'
    if with_sun:
        sun = station_icon('ciel_clair')
        symbol = (
            '<span class="weather-with-sun" aria-hidden="true">'
            f'<img class="sun-badge" src="data:image/png;base64,{sun}" alt="">'
            f'<span class="precipitation-symbol">{symbol}</span></span>'
        )
        title += ' et éclaircies'
    elif faint_sun:
        symbol = (
            '<span class="weather-faint-sun" aria-hidden="true">'
            '<span></span><span></span><span></span>'
            f'{symbol}</span>'
        )
        title += ' avec de timides éclaircies possibles'
    return f'<span class="weather-icon" role="img" aria-label="{title}" title="{title}">{symbol}</span>'


DAY_SKY_LABELS = ('Ensoleillé', 'Peu nuageux', 'Partiellement nuageux', 'Très nuageux', 'Couvert')
DAY_SKY_ASSETS = ('ciel_clair', 'peu_nuageux', 'partiellement_nuageux', 'tres_nuageux', None)


def day_cloud_condition(cloud):
    # Round exact halves up, as for the displayed temperatures.
    percent = floor(cloud + 0.5)
    category = sum(percent > limit for limit in (10, 30, 70, 90))
    return min(category, 3), DAY_SKY_LABELS[category]


def day_sky_icon(code, label, *, sunshine=0):
    # Code 3 covers both very cloudy and overcast skies.
    category = DAY_SKY_LABELS.index(label) if label else (4 if code == 3 else int(code))
    label = DAY_SKY_LABELS[category]
    symbol, _ = weather(code)
    faint_sun = label == 'Très nuageux' and pd.notna(sunshine) and sunshine >= 5 * 60
    return weather_icon(symbol, label, DAY_SKY_ASSETS[category], faint_sun=faint_sun), label


def local_banner_sky(conditions, observation, condition_hour, night):
    code, asset, condition = station_condition(conditions)
    source = f'Estimation du ciel à {condition_hour:%H:%M}'
    if observation:
        observed_code, description, observation_source = observation
        source = observation_source if observed_code is not None else f'{source} · {observation_source.removeprefix("Conditions prévues · ")}'
        if observed_code is not None:
            code, asset, condition = station_condition({'code': observed_code})
            condition = description or condition
            if not night and code in (0, 1, 2, 3):
                icon, label = day_sky_icon(code, description, sunshine=conditions.get('sun', 0))
                return icon, label, source
    cloud = conditions.get('cloud', float('nan'))
    if not night and (pd.isna(code) or code in (0, 1, 2, 3)) and pd.notna(cloud):
        icon, label = day_sky_icon(*day_cloud_condition(cloud), sunshine=conditions.get('sun', 0))
        return icon, label, source
    if (night and (not observation or observation[0] is None) and pd.notna(cloud)
            and (pd.isna(code) or code in (0, 1, 2, 3))
            and day_cloud_condition(cloud)[1] == 'Couvert'):
        return weather_icon('☁️', 'Couvert'), 'Couvert', source
    if (not observation or observation[0] is None) and code in (0, 1, 2, 3) and veiled_sky(conditions):
        return veil_icon(night), 'Ciel voilé', source
    if night and code == 0 and condition == 'Ciel clair':
        condition = 'Ciel serein'
    icon, _ = weather(code, night=night)
    if code == 2 and not night:
        asset = 'partiellement_nuageux'
    elif condition == 'Très nuageux':
        asset = 'tres_nuageux'
    elif code == 3 or (night and code in (0, 1, 2)) or (
            observation and observation[0] is not None and asset != 'bruine'):
        asset = None
    return weather_icon(icon, condition, asset), condition, source


def hero(target, location, heading, row, conditions, observation, condition_hour, *,
         reves_sky=None, night=False, background='day'):
    icon, condition, source = reves_sky or local_banner_sky(conditions, observation, condition_hour, night)
    if not icon.startswith('<span class="weather-icon"'):
        icon = weather_icon(icon, condition)
    temp = measure(row.get('temp', float('nan')), ' °C', 1)
    feel = measure(row.get('feel', float('nan')), ' °C', 1)
    sky_note = ''
    if source and source != 'Webcam de Rèves' and not source.startswith(('Observé à EBCI', 'Estimation')):
        sky_note = f'<div class="sub">{html.escape(source)}</div>'
    heading_note = ''
    if heading and not heading.startswith('Estimation'):
        heading_note = f'<div class="hero-heading">{html.escape(heading)} · Heure belge</div>'
    feel_source = row.get('feel_source', '')
    feel_note = ''
    if feel_source and not feel_source.startswith('Estimation'):
        feel_note = f'<div class="sub">{html.escape(feel_source)}</div>'
    target.markdown(f'''<div class="hero hero-{background}"><h1>Météo</h1>
    <div class="hero-location">{html.escape(location)}</div>
    <div class="sub">© 2026 David Vergucht</div>
    {heading_note}
    <div class="forecast-current"><div><div class="forecast-temperature">{temp}</div>
    <div class="forecast-feel">Ressenti {feel}{feel_note}</div><div class="forecast-condition">{html.escape(condition)}</div></div>{icon}</div>
    {sky_note}</div>''', unsafe_allow_html=True)
    return icon


def fog_icon():
    return weather_icon('🌫️', 'Brouillard possible', 'brouillard')


def fog_with_sun_icon():
    sun = station_icon('ciel_clair')
    fog = station_icon('brouillard')
    symbol = (
        '<span aria-hidden="true" style="position:relative;display:inline-block;width:100%;height:100%">'
        f'<img src="data:image/png;base64,{sun}" alt="" '
        'style="position:absolute;width:60%;height:60%;top:6%;left:0">'
        f'<img src="data:image/png;base64,{fog}" alt="" '
        'style="position:absolute;width:78%;height:auto;bottom:0;right:0">'
        '</span>'
    )
    return weather_icon(symbol, 'Brouillard et éclaircies')


def summary_icon(code, icon, label, night=False):
    asset = {0: 'ciel_clair', 1: 'peu_nuageux', 2: 'partiellement_nuageux'}.get(code) if not night else None
    return weather_icon(icon, label, asset)


DAY_PERIOD_ICONS = {
    3: ('tres_nuageux', 'Très nuageux'),
    51: ('bruine', 'Bruine'),
    53: ('bruine', 'Bruine'),
    55: ('bruine', 'Bruine'),
    61: ('pluie_faible', 'Pluie faible'),
    63: ('pluie_moderee', 'Pluie modérée'),
    65: ('pluie_forte', 'Pluie forte'),
    80: ('pluie_faible', 'Averses faibles'),
    81: ('pluie_moderee', 'Averses modérées'),
    82: ('pluie_forte', 'Averses fortes'),
    95: ('orage', 'Orage'),
    96: ('orage', 'Orage avec grêle'),
    99: ('orage', 'Orage avec grêle'),
}


def period_summary_icon(hours, start, end, sunrise, sunset, fog, *, representative=False, station_style=False, full_period=False):
    fog_count = 0 if fog is None else ((fog >= start) & (fog < end)).sum()
    if fog_count and (not representative or 2 * fog_count >= (end - start) / pd.Timedelta(hours=1)):
        return fog_icon()
    lit_start, lit_end = max(start, sunrise), min(end, sunset)
    night = lit_start >= lit_end
    if night or full_period:
        sample = hours.loc[(hours.index >= start) & (hours.index < end)]
    else:
        # The weather code describes the hour at its timestamp. Sunshine duration
        # is accumulated over the preceding hour.
        sample = hours.loc[(hours.index >= pd.Timestamp(lit_start).floor('h')) & (hours.index < lit_end)]
    weather_codes = sample['code']
    if representative:
        weather_codes = weather_codes[~weather_codes.isin([45, 48])]
    codes = weather_codes.mode()
    code = codes.iloc[-1] if not codes.empty else float('nan')
    if not night and not station_style and (pd.isna(code) or code in (0, 1, 2, 3)):
        cloud = sample.get('cloud', pd.Series(dtype=float)).mean()
        if pd.notna(cloud):
            sunshine = sunshine_seconds(hours, lit_start, lit_end)
            icon, _ = day_sky_icon(*day_cloud_condition(cloud), sunshine=sunshine)
            return icon
    if night and not station_style and (pd.isna(code) or code in (0, 1, 2, 3)):
        cloud = sample.get('cloud', pd.Series(dtype=float)).mean()
        if pd.notna(cloud) and day_cloud_condition(cloud)[1] == 'Couvert':
            return weather_icon('☁️', 'Couvert')
    if pd.notna(code) and code in (0, 1, 2, 3):
        if veiled_sky(sample.mean(numeric_only=True)):
            return weather_icon(veil_icon(night), 'Ciel voilé')
    if night and not station_style and (pd.isna(code) or code in (0, 1, 2, 3)):
        cloud = sample.get('cloud', pd.Series(dtype=float)).mean()
        if cloud >= 70:
            return weather_icon('☁️', 'Très nuageux', 'tres_nuageux')
        if cloud >= 40:
            icon, label = weather(2, night=night)
            return summary_icon(2, icon, label, night)
    if not night and (pd.isna(code) or code in (0, 1, 2, 3)):
        sunshine = sunshine_seconds(hours, lit_start, lit_end)
        daytime = (lit_end - lit_start).total_seconds()
        if sunshine >= daytime * .7:
            code = 0
        elif sunshine >= min(2700, daytime * .3) and (pd.isna(code) or code >= 2):
            code = 2
    icon, label = weather(code, night=night)
    if station_style and code == 3:
        return weather_icon(icon, label, 'tres_nuageux')
    if not station_style and code in DAY_PERIOD_ICONS:
        asset, label = DAY_PERIOD_ICONS[code]
        return weather_icon(icon, label, asset)
    return summary_icon(code, icon, label, night)


def period_temperature(week, start, end, selection):
    sample = week.loc[(week.index >= start) & (week.index < end)]
    available = sample['temp'].dropna()
    if available.empty:
        return float('nan'), float('nan')
    hour = available.idxmax() if selection == 'max' else available.idxmin()
    return sample.at[hour, 'temp'], sample.at[hour, 'feel']


def lowest_dawn(frames, day, model_forecasts=()):
    start, end = day.replace(hour=4), day.replace(hour=10)
    candidates = []
    for frame in frames:
        temperatures = period_temperature(frame.set_index('time'), start, end, 'min')
        if pd.notna(temperatures[0]):
            candidates.append(temperatures)
    fallback = min(candidates, key=lambda pair: pair[0], default=(float('nan'), float('nan')))
    return period_model_minima(model_forecasts, start, end, fallback)


@st.cache_data(ttl=30 * 3600, max_entries=2048, show_spinner=False)
def settled_dawn(latitude, longitude, day, _frames, _model_forecasts=()):
    temperature, feel = lowest_dawn(_frames, day, _model_forecasts)
    if pd.isna(temperature):
        raise LookupError('Prévision à l’aube indisponible')
    return temperature, feel


def day_periods(now):
    day = now.normalize()
    periods = []
    for date in (day, day + pd.DateOffset(days=1)):
        for label, begin, end in (('Nuit', 0, 6), ('Matin', 6, 12),
                                  ('Après-midi', 12, 18), ('Soirée', 18, 24)):
            start = date.replace(hour=begin)
            finish = date.replace(hour=end) if end < 24 else date + pd.DateOffset(days=1)
            if now < finish:
                periods.append((label, start, finish))
    return periods[:4]


def period_model_minima(model_forecasts, start, end, fallback):
    first_hour = pd.Timestamp(start).tz_convert('UTC').ceil('h')
    last_bound = pd.Timestamp(end).tz_convert('UTC')
    hours = pd.date_range(first_hour, last_bound, freq='h', inclusive='left')
    minima, feels = [], []
    for forecast in model_forecasts:
        temperatures = forecast['temp'].reindex(hours)
        if temperatures.empty or temperatures.isna().any():
            continue
        coldest_hour = temperatures.idxmin()
        minima.append(temperatures.at[coldest_hour])
        feel = forecast.at[coldest_hour, 'feel']
        if pd.notna(feel):
            feels.append(feel)
    if not minima:
        return fallback
    return sum(minima) / len(minima), sum(feels) / len(feels) if feels else float('nan')


def render_day(week, now, latitude, longitude, frames, *, night_models=(), period_models=None):
    if period_models is None:
        period_models = tuple(series.to_frame('temp').assign(feel=float('nan')) for series in night_models)
    hour = pd.Timedelta(hours=1)
    periods = day_periods(now)
    fog, fog_agreement = confirmed_fog_hours(frames, periods[0][1])
    cards = []
    for label, start, end in periods:
        sunrise, sunset = daylight_times(latitude, longitude, start)
        if label == 'Matin':
            caption = 'Min. à l’aube'
            day = start.normalize()
            if now >= day.replace(hour=9):
                try:
                    temperature, feel = settled_dawn(latitude, longitude, day, frames, period_models)
                except LookupError:
                    temperature = feel = float('nan')
            else:
                temperature, feel = lowest_dawn(frames, day, period_models)
        elif label == 'Soirée':
            caption = 'Max. en début de soirée'
            temperature, feel = period_temperature(week, start, start.replace(hour=21), 'max')
        else:
            afternoon = label == 'Après-midi'
            caption = 'Max. de l’après-midi' if afternoon else 'Min. de la nuit'
            temperature, feel = period_temperature(week, start, end, 'max' if afternoon else 'min')
            if label == 'Nuit':
                temperature, feel = period_model_minima(period_models, start, end, (temperature, feel))

        agreement_hours = fog_agreement[(fog_agreement >= start) & (fog_agreement < end)]
        if agreement_hours.isin(agreement_hours + hour).any():
            icon = fog_icon()
        else:
            icon = period_summary_icon(week, start, end, sunrise, sunset, fog,
                                       representative=True, full_period=True)
        if label == 'Nuit':
            previous_evening = start - pd.DateOffset(days=1)
            date_label = f'<span class="period-date">{previous_evening:%d/%m} → {start:%d/%m}</span>'
        else:
            date_label = f'<span class="period-date">{start:%d/%m}</span>' if start.date() != now.date() else ''
        cards.append(
            f'<div class="day-period"><strong>{label}</strong>{date_label}{icon}'
            f'<div class="period-temperature">{caption}<b>{whole_degrees(temperature)}</b></div>'
            f'<div class="period-feel">Ressenti {whole_degrees(feel)}</div></div>'
        )
    st.markdown('<div class="day-periods">' + ''.join(cards) + '</div>', unsafe_allow_html=True)
    day = now.normalize()
    next_day = day + pd.DateOffset(days=1)
    wind = week.loc[(week.index >= day) & (week.index < next_day), 'wind']
    gusts = preceding_hour_values(week, day, next_day)['gust']
    cards = [('Précipitations', measure(daily_precipitation(week, day), ' mm', 1)),
             ('Vent moyen', measure(wind.mean(), ' km/h')),
             ('Rafales max.', measure(gusts.max(), ' km/h'))]
    st.markdown('<div class="day-cards">' + ''.join(
        f'<div class="day-card"><b>{label}</b><strong>{value}</strong></div>' for label, value in cards
    ) + '</div>', unsafe_allow_html=True)


def fog_levels(frame):
    values = frame.reindex(columns=['visibility', 'rh', 'temp', 'dew', 'lowcloud', 'code'])
    visibility = values['visibility']
    levels = pd.Series(0, index=frame.index, dtype=int)
    for level, limit in enumerate((1000, 500, 200, 50), 1):
        levels = levels.mask(visibility.lt(limit), level)
    proxy = values['rh'].ge(97) & (values['temp'] - values['dew']).le(1) & values['lowcloud'].ge(70)
    return levels.mask(levels.eq(0) & (values['code'].isin([45, 48]) | (visibility.isna() & proxy)), 1)


def confirmed_fog_hours(frames, start):
    votes = pd.DatetimeIndex([], tz=start.tz)
    persistent_hours = votes
    one_hour = pd.Timedelta(hours=1)
    for frame in frames:
        forecast = frame.loc[frame['time'].ge(start)]
        code = forecast['code'].isin([45, 48])
        low_visibility = forecast['visibility'].lt(1000)
        dry = forecast['rain'].le(0.1) & forecast['snow'].le(0.1)
        fog = code | (low_visibility & dry)
        signal = pd.DatetimeIndex(forecast.loc[fog, 'time']).unique()
        adjacent = signal.isin(signal + one_hour) | signal.isin(signal - one_hour)
        persistent_hours = persistent_hours.union(signal[adjacent])
        votes = votes.append(signal)
    agreement = votes[votes.duplicated()].unique().sort_values()
    return persistent_hours.union(agreement).sort_values(), agreement


def preceding_hour_values(hours, start, end):
    # The hourly amount labelled 12 h fell between 11 h and 12 h.
    return hours.loc[(hours.index > start) & (hours.index <= end)]


def daily_precipitation(hours, day):
    next_day = day + pd.DateOffset(days=1)
    expected_hours = int((next_day - day) / pd.Timedelta(hours=1))
    amounts = preceding_hour_values(hours, day, next_day)['rain']
    return amounts.sum(min_count=expected_hours)


def sunshine_seconds(hours, start, end):
    sunshine = 0.0
    hour = pd.Timedelta(hours=1)
    for valid_at, seconds in hours['sun'].dropna().items():
        overlap = max(0, (min(valid_at, end) - max(valid_at - hour, start)).total_seconds())
        sunshine += min(max(0, seconds), overlap)
    return sunshine


def snow_precipitation_icon(*, mixed=False, with_sun=False):
    asset, ratio = ('eclaircies_pluie', '199/167') if with_sun else ('pluie_faible', '177/114')
    artwork = station_icon(asset)
    snowflake = (
        '<span style="width:29%;height:100%;'
        'background:linear-gradient(90deg,transparent 39%,#d1efff 39% 61%,transparent 61%),'
        'linear-gradient(30deg,transparent 39%,#d1efff 39% 61%,transparent 61%),'
        'linear-gradient(150deg,transparent 39%,#d1efff 39% 61%,transparent 61%)"></span>'
    )
    # Keep the drops visible when the forecast combines rain and snow.
    drop_cover = '' if mixed else (
        '<span style="position:absolute;left:38.5%;top:67.7%;width:29%;height:30%;'
        'background:#ecf2f9"></span>'
    )
    symbol = (
        '<span aria-hidden="true" style="position:relative;display:block;width:100%;'
        f'aspect-ratio:{ratio}">'
        f'<img src="data:image/png;base64,{artwork}" alt="" style="display:block">'
        f'{drop_cover}'
        '<span style="position:absolute;top:100%;left:26%;width:55%;height:20%;'
        'display:flex;align-items:center;justify-content:space-between">'
        f'{snowflake * 3}</span></span>'
    )
    if mixed:
        label = 'Averses de neige fondante et éclaircies' if with_sun else 'Neige fondante'
    else:
        label = 'Neige et éclaircies'
    return weather_icon(symbol, label)


def summary_period_icon(hours, start, end, sunrise, sunset, fog):
    codes = hours.loc[(hours.index >= start) & (hours.index < end), 'code']
    amounts = preceding_hour_values(hours, start, end)
    lit_start, lit_end = max(start, sunrise), min(end, sunset)
    sunshine = sunshine_seconds(hours, lit_start, lit_end)
    has_clear_spells = sunshine >= 45 * 60
    if codes.ge(95).any():
        return weather_icon('⛈️', 'Orages', 'orage', with_sun=has_clear_spells)
    if codes.isin(FREEZING_CODES).any():
        return weather_icon('🌧️', FREEZING_LABEL, with_sun=has_clear_spells)
    # Total precipitation includes snowfall. Require liquid and snow in the same hour.
    liquid = amounts.reindex(columns=['liquid', 'showers']).sum(axis=1, min_count=1)
    snow = amounts.get('snow', pd.Series(float('nan'), index=amounts.index))
    if (liquid.ge(0.05) & snow.ge(0.1)).any():
        return snow_precipitation_icon(mixed=True, with_sun=has_clear_spells)
    if codes.isin([71, 73, 75, 77, 85, 86]).any() or amounts.get('snow', pd.Series(dtype=float)).sum() >= 0.1:
        if has_clear_spells:
            return snow_precipitation_icon(with_sun=True)
        return weather_icon('🌨️', 'Neige')
    rain = amounts['rain']
    if codes.isin([65, 82]).any() or rain.max() >= 4:
        return weather_icon('🌧️', 'Pluie forte', 'pluie_forte', with_sun=has_clear_spells)
    if codes.isin([63, 81]).any() or rain.max() >= 1:
        if has_clear_spells:
            return weather_icon('🌦️', 'Pluie modérée et éclaircies', 'eclaircies_pluie')
        return weather_icon('🌧️', 'Pluie modérée', 'pluie_moderee')
    if codes.isin([51, 53, 55]).any():
        if has_clear_spells:
            return weather_icon('🌦️', 'Bruine et éclaircies', 'eclaircies_pluie')
        return weather_icon('🌦️', 'Bruine', 'bruine')
    if codes.isin([61, 80]).any() or rain.sum(min_count=1) >= 0.05:
        if has_clear_spells:
            return weather_icon('🌦️', 'Pluie faible et éclaircies', 'eclaircies_pluie')
        return weather_icon('🌧️', 'Pluie faible', 'pluie_faible')
    # Fog can form before sunrise and lift during the same forecast period.
    has_fog = codes.isin([45, 48]).any() or ((fog >= start) & (fog < end)).any()
    if has_fog:
        return fog_with_sun_icon() if has_clear_spells else fog_icon()
    if has_clear_spells:
        daylight_codes = hours.loc[
            (hours.index >= pd.Timestamp(lit_start).floor('h')) & (hours.index < lit_end), 'code'
        ]
        has_clouds = daylight_codes.isin([1, 2, 3]).any()
        daylight_duration = (lit_end - lit_start).total_seconds()
        if not has_clouds and sunshine >= 0.9 * daylight_duration:
            return weather_icon('☀️', 'Ensoleillé', 'ciel_clair')
        if sunshine < 0.5 * daylight_duration:
            return weather_icon('⛅', 'Nuageux avec éclaircies', 'partiellement_nuageux')
        return weather_icon('🌤️', 'Éclaircies', 'peu_nuageux')
    return period_summary_icon(hours, start, end, sunrise, sunset, None,
                               representative=True, station_style=True)


def render_summary(week, days, latitude, longitude, fog):
    st.caption('Min. / max. · Soleil estimé · Précipitations · Rafales max.')
    for day in days:
        hours = week.loc[week.index.date == day.date()]
        cells = [f'<strong>{DAYS[day.dayofweek]} <br>{day:%d/%m}</strong>']
        if hours.empty or hours['temp'].isna().all():
            cells.append('<span>Données indisponibles</span>')
        else:
            sunrise, sunset = daylight_times(latitude, longitude, day)
            noon = day.replace(hour=12)
            next_day = day + pd.DateOffset(days=1)
            periods = ((day.replace(hour=6), noon), (noon, day.replace(hour=22)))
            hours_with_end = week.loc[(week.index >= day) & (week.index <= next_day)]
            icons = [summary_period_icon(hours_with_end, begin, end, sunrise, sunset, fog)
                     for begin, end in periods]
            daily_intervals = preceding_hour_values(hours_with_end, day, next_day)
            daylight_start = max(periods[0][0], sunrise)
            daylight_end = min(periods[-1][1], sunset)
            daylight_sun = preceding_hour_values(
                hours_with_end, daylight_start, pd.Timestamp(daylight_end).ceil('h')
            )['sun']
            sun_hours = (
                sunshine_seconds(hours_with_end, daylight_start, daylight_end) / 3600
                if daylight_sun.notna().all() else float('nan')
            )
            weather = ' → '.join(icons)
            cells += [
                weather,
                f'{measure(hours.temp.min(), "°")} / {measure(hours.temp.max(), "°")}',
                f'<span class="mobile-metric">Soleil</span>☀️ {measure(sun_hours, " h", 1)}',
                f'<span class="mobile-metric">Pluie</span>💧 {measure(daily_precipitation(hours_with_end, day), " mm", 1)}',
                f'<span class="mobile-metric">Rafales</span>💨 {measure(daily_intervals.gust.max(), " km/h")}',
            ]
        st.markdown('<div class="forecast-day">' + ''.join(f'<div>{c}</div>' for c in cells) + '</div>',
                    unsafe_allow_html=True)


def render_charts(week, days):
    st.caption('Heure belge')
    x = week.index.tz_localize(None)
    specs = [
        ('Température et ressenti', '°C', [('temp', 'Température', '#40c9ff'), ('feel', 'Ressenti', '#ffc55a')], False),
        ('Durée de soleil estimée', 'min/h', [('sun', 'Soleil', '#ffef00')], True),
        ('Pluie prévue', 'mm/h', [('liquid', 'Pluie', '#40c9ff')], True),
        ('Vent et rafales', 'km/h', [('wind', 'Vent', '#70e0ed'), ('gust', 'Rafales', '#4c9dff')], False),
    ]
    for title, unit, traces, bars in specs:
        st.subheader(title)
        fig = go.Figure()
        for field, label, color in traces:
            values = week[field] / 60 if field == 'sun' else week[field]
            if not values.notna().any():
                continue
            if bars:
                fig.add_bar(x=x, y=values, name=label, marker_color=color)
                if field == 'liquid':
                    fig.update_traces(
                        customdata=values.map(lambda value: measure(value, '', 1)),
                        hovertemplate='%{customdata} mm/h<extra>Pluie</extra>',
                    )
            else:
                precision = '.1f' if unit == '°C' else '.0f'
                fig.add_scatter(x=x, y=values, name=label, line={'color': color}, mode='lines',
                                hovertemplate=f'%{{y:{precision}}} {unit}<extra>{label}</extra>')
        if not fig.data:
            st.info('Aucune donnée disponible pour ce graphique.')
            continue
        fig.update_layout(
            template='plotly_dark', height=310, margin=dict(l=10, r=12, t=10, b=70),
            yaxis_title=unit, hovermode='x unified', legend=dict(orientation='h', y=-0.25),
            dragmode=False,
        )
        fig.update_xaxes(tickvals=days.tz_localize(None),
                         ticktext=[f'{DAYS[d.dayofweek]}<br>{d:%d/%m}' for d in days],
                         hoverformat='%d/%m %H:%M', fixedrange=True)
        fig.update_yaxes(fixedrange=True)
        if unit == '°C':
            values = week[['temp', 'feel']].stack()
            low, high = values.min(), values.max()
            step = 1 if high - low <= 16 else 2 if high - low <= 32 else 5
            fig.update_yaxes(tickmode='linear', tick0=0, dtick=step, tickformat='+d',
                             zeroline=True, zerolinecolor='#f4f7ff', zerolinewidth=3,
                             range=[floor(low / step) * step - step / 2,
                                    ceil(high / step) * step + step / 2], automargin=True)
        elif unit in ('km/h', 'mm/h'):
            if unit == 'km/h':
                peak = week[['wind', 'gust']].max().max()
                step = 10 if peak < 60 else 20 if peak < 120 else 30
            else:
                peak = week['liquid'].max()
                target = max(peak / 4, 0.1)
                scale = 10 ** floor(log10(target))
                step = next(multiplier * scale for multiplier in (1, 2, 5, 10)
                            if multiplier * scale >= target)
            upper = (floor(round(peak / step, 10)) + 1) * step
            # Leave the highest grid line inside the plot instead of at its edge.
            fig.update_yaxes(tickmode='linear', tick0=0, dtick=step, showgrid=True,
                             range=[0, upper + 0.12 * step], automargin=True)
        light_mode = st.session_state.get('light_background', False)
        if light_mode:
            fig.update_layout(paper_bgcolor='#000000', plot_bgcolor='#000000',
                              font_color='#f1f5f9', legend_font_color='#f1f5f9')
            fig.update_xaxes(color='#e2e8f0', gridcolor='#43516a')
            fig.update_yaxes(color='#e2e8f0', gridcolor='#43516a')
        st.plotly_chart(
            fig, use_container_width=True, key=f'fixed_chart_{traces[0][0]}',
            theme=None if light_mode else 'streamlit',
            config={
                'displayModeBar': False,
                'scrollZoom': False,
                'doubleClick': False,
            },
        )

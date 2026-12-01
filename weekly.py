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
    if code in (56, 57, 66, 67):
        return code, 'pluie_faible', 'Précipitations verglaçantes'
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
    if code == 0 or cloud < 22:
        return 0, 'ciel_clair', 'Ciel clair'
    if sun >= .65 or code == 1 or cloud < 45:
        return 1, 'peu_nuageux', 'Peu nuageux'
    if sun >= .25 or code == 2 or cloud < 70:
        return 2, 'partiellement_nuageux', 'Partiellement nuageux'
    if pd.notna(cloud) and cloud < 90:
        return 3, 'tres_nuageux', 'Très nuageux'
    if code == 3 or pd.notna(cloud):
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


def weather_icon(symbol, label, asset=None, *, with_sun=False):
    title = html.escape(label)
    if asset:
        symbol = f'<img src="data:image/png;base64,{station_icon(asset)}" alt="">'
    if with_sun:
        sun = station_icon('ciel_clair')
        symbol = (
            '<span class="weather-with-sun" aria-hidden="true">'
            f'{symbol}<img class="sun-badge" src="data:image/png;base64,{sun}" alt=""></span>'
        )
        title += ' et éclaircies'
    return f'<span class="weather-icon" role="img" aria-label="{title}" title="{title}">{symbol}</span>'


def local_banner_sky(conditions, observation, condition_hour, night):
    code, asset, condition = station_condition(conditions)
    source = f'Estimation du ciel à {condition_hour:%H:%M}'
    if observation:
        observed_code, description, observation_source = observation
        source = observation_source if observed_code is not None else f'{source} · {observation_source.removeprefix("Conditions prévues · ")}'
        if observed_code is not None:
            code, asset, condition = station_condition({'code': observed_code})
            condition = description or condition
    if (not observation or observation[0] is None) and code in (0, 1, 2, 3) and veiled_sky(conditions):
        return veil_icon(night), 'Ciel voilé', source
    if night and code == 0 and condition == 'Ciel clair':
        condition = 'Ciel serein'
    icon, _ = weather(code, night=night)
    if code == 2 and not night:
        asset = 'partiellement_nuageux'
    elif code == 3 or (night and code in (0, 1, 2)) or (observation and observation[0] is not None):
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
    if source and not source.startswith(('Observé à EBCI', 'Estimation')):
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


def period_summary_icon(hours, start, end, sunrise, sunset, fog, *, representative=False, station_style=False):
    fog_count = 0 if fog is None else ((fog >= start) & (fog < end)).sum()
    if fog_count and (not representative or 2 * fog_count >= (end - start) / pd.Timedelta(hours=1)):
        return fog_icon()
    lit_start, lit_end = max(start, sunrise), min(end, sunset)
    night = lit_start >= lit_end
    if night:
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
    if pd.notna(code) and code in (0, 1, 2, 3):
        if veiled_sky(sample.mean(numeric_only=True)):
            return weather_icon(veil_icon(night), 'Ciel voilé')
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


def lowest_dawn(frames, sunrise):
    hour = pd.Timedelta(hours=1)
    candidates = []
    for frame in frames:
        temperatures = period_temperature(frame.set_index('time'), sunrise - hour, sunrise + hour, 'min')
        if pd.notna(temperatures[0]):
            candidates.append(temperatures)
    return min(candidates, key=lambda pair: pair[0], default=(float('nan'), float('nan')))


@st.cache_data(ttl=30 * 3600, max_entries=2048, show_spinner=False)
def settled_dawn(latitude, longitude, sunrise, _frames):
    temperature, feel = lowest_dawn(_frames, sunrise)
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


def render_day(week, now, latitude, longitude, observed_icon, frames):
    hour = pd.Timedelta(hours=1)
    current_hour = now.tz_convert('UTC').floor('h').tz_convert(now.tzinfo)
    fog, fog_agreement = confirmed_fog_hours(frames, current_hour)
    cards = []
    for label, start, end in day_periods(now):
        sunrise, sunset = daylight_times(latitude, longitude, start)
        if label == 'Matin':
            caption = 'Min. à l’aube'
            if now >= sunrise + hour:
                try:
                    temperature, feel = settled_dawn(latitude, longitude, sunrise, frames)
                except LookupError:
                    temperature = feel = float('nan')
            else:
                temperature, feel = lowest_dawn(frames, sunrise)
        elif label == 'Soirée':
            caption = 'Max. en début de soirée'
            temperature, feel = period_temperature(week, start, start.replace(hour=21), 'max')
        else:
            afternoon = label == 'Après-midi'
            caption = 'Max. de l’après-midi' if afternoon else 'Min. de la nuit'
            temperature, feel = period_temperature(week, start, end, 'max' if afternoon else 'min')

        daytime_card = label in ('Matin', 'Après-midi')
        after_daylight = daytime_card and now >= sunset and start < sunset
        agreement_hours = fog_agreement[(fog_agreement >= start) & (fog_agreement < end)]
        if agreement_hours.isin(agreement_hours + hour).any():
            icon = fog_icon()
        elif start <= now < end and observed_icon and (not daytime_card or sunrise <= now < sunset):
            icon = observed_icon
        else:
            icon_start = start if after_daylight else max(start, current_hour)
            icon_end = min(end, sunset) if after_daylight else end
            icon = period_summary_icon(week, icon_start, icon_end, sunrise, sunset, fog,
                                       representative=True)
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
    valid_at = current_hour + hour
    if valid_at not in week.index:
        st.info('Données horaires indisponibles.')
        return
    row = week.loc[valid_at]
    cards = [('Pluie', measure(row['rain'], ' mm', 1)), ('Vent', measure(row['wind'], ' km/h')),
             ('Rafales', measure(row['gust'], ' km/h'))]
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


def sunshine_seconds(hours, start, end):
    sunshine = 0.0
    hour = pd.Timedelta(hours=1)
    for valid_at, seconds in hours['sun'].dropna().items():
        overlap = max(0, (min(valid_at, end) - max(valid_at - hour, start)).total_seconds())
        sunshine += min(max(0, seconds), overlap)
    return sunshine


def summary_period_icon(hours, start, end, sunrise, sunset, fog):
    codes = hours.loc[(hours.index >= start) & (hours.index < end), 'code']
    amounts = preceding_hour_values(hours, start, end)
    lit_start, lit_end = max(start, sunrise), min(end, sunset)
    sunshine = sunshine_seconds(hours, lit_start, lit_end)
    has_clear_spells = sunshine >= 45 * 60
    if codes.ge(95).any():
        return weather_icon('⛈️', 'Orages', 'orage', with_sun=has_clear_spells)
    if codes.isin([56, 57, 66, 67]).any():
        return weather_icon('🌧️', 'Précipitations verglaçantes', with_sun=has_clear_spells)
    if codes.isin([71, 73, 75, 77, 85, 86]).any() or amounts.get('snow', pd.Series(dtype=float)).sum() >= 0.1:
        return weather_icon('🌨️', 'Neige', with_sun=has_clear_spells)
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
    agreement = fog[(fog >= lit_start) & (fog < lit_end)]
    hour = pd.Timedelta(hours=1)
    if agreement.isin(agreement + hour).any():
        if has_clear_spells:
            sun = station_icon('ciel_clair')
            mist = station_icon('brouillard')
            symbol = (
                '<span class="fog-sun" aria-hidden="true">'
                f'<img src="data:image/png;base64,{sun}" alt="">'
                f'<img src="data:image/png;base64,{mist}" alt=""></span>'
            )
            return weather_icon(symbol, 'Brouillard et éclaircies')
        fog_duration = sum((min(at + hour, lit_end) - at).total_seconds() for at in agreement)
        half_daylight = (lit_end - lit_start).total_seconds() / 2
        if fog_duration > half_daylight and sunshine < half_daylight:
            return fog_icon()
    if has_clear_spells:
        if sunshine >= 0.7 * (lit_end - lit_start).total_seconds():
            return weather_icon('☀️', 'Ensoleillé', 'ciel_clair')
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
            precipitation = daily_intervals['rain']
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
                f'<span class="mobile-metric">Pluie</span>💧 {measure(precipitation.sum(min_count=len(hours)), " mm", 1)}',
                f'<span class="mobile-metric">Rafales</span>💨 {measure(daily_intervals.gust.max(), " km/h")}',
            ]
        st.markdown('<div class="forecast-day">' + ''.join(f'<div>{c}</div>' for c in cells) + '</div>',
                    unsafe_allow_html=True)


def render_charts(week, days):
    st.caption('Heure belge')
    x = week.index.tz_localize(None)
    specs = [
        ('Température et ressenti', '°C', [('temp', 'Température', '#40c9ff'), ('feel', 'Ressenti', '#ffc55a')], False),
        ('Durée de soleil estimée', 'min/h', [('sun', 'Soleil', '#ffc55a')], True),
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
        )
        fig.update_xaxes(tickvals=days.tz_localize(None),
                         ticktext=[f'{DAYS[d.dayofweek]}<br>{d:%d/%m}' for d in days],
                         hoverformat='%d/%m %H:%M')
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
        st.plotly_chart(fig, use_container_width=True, key=f'chart_{traces[0][0]}')

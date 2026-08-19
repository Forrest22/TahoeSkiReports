"""Client for Open-Meteo's forecast + historical archive APIs.

https://open-meteo.com -- free, no API key for non-commercial use. Plain
JSON HTTP, no browser automation required.

- Forecast API (api.open-meteo.com/v1/forecast): recent days + today, via
  the `past_days` parameter.
- Historical archive API (archive-api.open-meteo.com/v1/archive): any past
  date range back to 1940, but lags real time by a few days while upstream
  reanalysis catches up.

fetch_daily_snow() stitches the two: archive for everything old enough to
be authoritative, forecast's past_days for the recent tail archive doesn't
have yet. This is what both "recent conditions" (day/two_day/seven_day) and
incremental season-total accumulation are built on.

Unit conversion happens in exactly one place (_cm_to_in/_m_to_in below), and
every response's daily_units is asserted against what we're converting from
-- if Open-Meteo ever changes its default units, this fails loudly instead
of silently mis-scaling every number on the site.
"""

from datetime import date, timedelta

import http_client

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

DAILY_VARS = "snowfall_sum,snow_depth_max"
EXPECTED_UNITS = {"snowfall_sum": "cm", "snow_depth_max": "m"}

# The archive API's reanalysis needs a few days to catch up to real time;
# asking it for anything more recent than this returns nulls. Padded above
# what Open-Meteo documents informally, to be safe rather than clever.
ARCHIVE_LAG_DAYS = 5

# Forecast API's `past_days` ceiling (documented Open-Meteo limit).
FORECAST_MAX_PAST_DAYS = 92


def _cm_to_in(cm):
	return None if cm is None else cm * 0.3937007874


def _m_to_in(m):
	return None if m is None else m * 39.37007874


def _assert_units(daily_units):
	for field, expected in EXPECTED_UNITS.items():
		actual = daily_units.get(field)
		if actual != expected:
			raise ValueError(
				f"Open-Meteo returned unexpected units for {field}: "
				f"got {actual!r}, expected {expected!r}. Conversion factors "
				f"in openmeteo_client.py need updating before trusting any "
				f"numbers from this response."
			)


def _daily_rows(payload):
	"""Turn Open-Meteo's column-oriented {time: [...], snowfall_sum: [...]}
	response into a list of {date, snowfall_in, snow_depth_in} rows."""
	_assert_units(payload["daily_units"])
	daily = payload["daily"]
	rows = []
	for i, day in enumerate(daily["time"]):
		rows.append({
			"date": day,
			"snowfall_in": _cm_to_in(daily["snowfall_sum"][i]),
			"snow_depth_in": _m_to_in(daily["snow_depth_max"][i]),
		})
	return rows


def _fetch_archive(lat, lon, elevation_m, start_date, end_date, timezone):
	params = {
		"latitude": lat, "longitude": lon, "elevation": elevation_m,
		"start_date": start_date.isoformat(), "end_date": end_date.isoformat(),
		"daily": DAILY_VARS, "timezone": timezone,
	}
	payload = http_client.get_json(ARCHIVE_URL, params=params)
	return _daily_rows(payload)


def _fetch_forecast_recent(lat, lon, elevation_m, past_days, timezone):
	past_days = min(past_days, FORECAST_MAX_PAST_DAYS)
	params = {
		"latitude": lat, "longitude": lon, "elevation": elevation_m,
		"daily": DAILY_VARS, "past_days": past_days, "forecast_days": 1,
		"timezone": timezone,
	}
	payload = http_client.get_json(FORECAST_URL, params=params)
	return _daily_rows(payload)


def fetch_daily_snow(lat, lon, elevation_m, start_date, end_date, timezone="UTC"):
	"""Daily {date, snowfall_in, snow_depth_in} rows for [start_date,
	end_date] inclusive, stitching archive (authoritative) with forecast's
	past_days (for the recent tail archive doesn't have yet). Handles
	arbitrarily old start_date (e.g. a season-start backfill after months
	without a run) since the archive API covers back to 1940."""
	today = date.today()
	archive_end = min(end_date, today - timedelta(days=ARCHIVE_LAG_DAYS))

	rows = []
	if start_date <= archive_end:
		rows.extend(_fetch_archive(lat, lon, elevation_m, start_date, archive_end, timezone))

	recent_start = max(start_date, archive_end + timedelta(days=1))
	if recent_start <= end_date:
		past_days = (today - recent_start).days
		if past_days >= 0:
			recent_rows = _fetch_forecast_recent(lat, lon, elevation_m, past_days, timezone)
			rows.extend(r for r in recent_rows if recent_start.isoformat() <= r["date"] <= end_date.isoformat())

	rows.sort(key=lambda r: r["date"])
	return rows


def fetch_recent_conditions(lat, lon, elevation_m, timezone="UTC"):
	"""snow_depth_in (latest day) + day/two_day/seven_day snowfall sums, for
	the "current conditions" fields on a resort page."""
	today = date.today()
	rows = fetch_daily_snow(lat, lon, elevation_m, today - timedelta(days=7), today, timezone)
	if not rows:
		return {"snow_depth_in": None, "day_in": None, "two_day_in": None, "seven_day_in": None}

	def sum_last(n):
		recent = rows[-n:]
		values = [r["snowfall_in"] for r in recent if r["snowfall_in"] is not None]
		return round(sum(values), 1) if values else None

	return {
		"snow_depth_in": rows[-1]["snow_depth_in"] and round(rows[-1]["snow_depth_in"], 1),
		"day_in": sum_last(1),
		"two_day_in": sum_last(2),
		"seven_day_in": sum_last(7),
	}

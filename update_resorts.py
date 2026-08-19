#!/usr/bin/env python3
"""Refreshes reports.json from openskistats.org (terrain) and Open-Meteo
(conditions). This is the ONLY thing in this repo that calls either upstream
API -- run it by hand whenever you want fresh data. It is never triggered by
a web request and never scheduled; reports.py only ever reads whatever this
script last wrote.

Usage:
    python3 update_resorts.py                  # refresh whatever's stale
    python3 update_resorts.py --force           # refresh everything regardless of staleness
    python3 update_resorts.py --only kirkwood   # refresh just one resort
    python3 update_resorts.py --dry-run         # show what would change, write nothing
"""

import argparse
import fcntl
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR / "src"))

import json_store  # noqa: E402
import openmeteo_client  # noqa: E402
import openskistats_client  # noqa: E402

REPORTS_JSON = BASE_DIR / "reports.json"
DEMO_REPORTS_JSON = BASE_DIR / "demo-reports.json"
LOCK_PATH = BASE_DIR / "reports.json.lock"
SKI_AREAS_CACHE = BASE_DIR / ".cache" / "ski-areas.json"

TERRAIN_MAX_AGE = timedelta(days=30)
CONDITIONS_MAX_AGE = timedelta(hours=6)
SEASON_START_MONTH_DAY = (10, 1)  # Oct 1, hardcoded (decision 4a) -- the site
# mostly tracks US resorts, not worth hemisphere-aware complexity right now.


def utcnow():
	return datetime.now(timezone.utc)


def is_stale(updated_at_str, max_age):
	if not updated_at_str:
		return True
	try:
		updated_at = datetime.fromisoformat(updated_at_str)
	except ValueError:
		return True
	if updated_at.tzinfo is None:
		updated_at = updated_at.replace(tzinfo=timezone.utc)
	return utcnow() - updated_at > max_age


def season_start_for(today):
	year = today.year if (today.month, today.day) >= SEASON_START_MONTH_DAY else today.year - 1
	return date(year, *SEASON_START_MONTH_DAY)


def load_reports():
	if REPORTS_JSON.exists():
		return json_store.load_json(REPORTS_JSON)
	print(f"{REPORTS_JSON.name} not found; bootstrapping from {DEMO_REPORTS_JSON.name}")
	return json_store.load_json(DEMO_REPORTS_JSON)


def refresh_terrain(resort, ski_areas, force):
	terrain = resort.get("terrain") or {}
	if not force and not is_stale(terrain.get("updated_at"), TERRAIN_MAX_AGE):
		return False

	area = openskistats_client.get_by_id(resort["openskistats_id"], ski_areas)
	if area is None:
		print(f"  WARNING: openskistats_id {resort['openskistats_id']!r} not found upstream; "
			f"skipping terrain refresh for {resort['slug']}")
		return False

	resort["terrain"] = {
		"region": area.get("region"),
		"run_count": area.get("run_count"),
		"lift_count": area.get("lift_count"),
		"vertical_drop_m": area.get("vertical_drop"),
		"min_elevation_m": area.get("min_elevation"),
		"max_elevation_m": area.get("max_elevation"),
		"bearing_mean": area.get("bearing_mean"),
		"latitude": area.get("latitude"),
		"longitude": area.get("longitude"),
		"websites": area.get("ski_area_websites") or [],
		"updated_at": utcnow().isoformat(),
	}
	return True


def refresh_conditions(resort, force):
	conditions = resort.get("conditions") or {}
	if not force and not is_stale(conditions.get("updated_at"), CONDITIONS_MAX_AGE):
		return False

	terrain = resort.get("terrain") or {}
	lat, lon = terrain.get("latitude"), terrain.get("longitude")
	if lat is None or lon is None:
		print(f"  WARNING: {resort['slug']} has no terrain lat/long yet; "
			f"skipping conditions refresh (run without --only first, or check openskistats_id)")
		return False
	elevation_m = terrain.get("min_elevation_m") or 0

	print(f"  fetching conditions for {resort['slug']}...")
	recent = openmeteo_client.fetch_recent_conditions(lat, lon, elevation_m)

	# season_total_in accumulates incrementally (decision 4b): fetch only the
	# delta since season_total_through, not the whole season each run.
	# Cheaper than recomputing from scratch, at the accepted cost of no
	# self-healing if a run is missed or upstream data is later corrected.
	today = date.today()
	season_start = season_start_for(today)
	through_str = conditions.get("season_total_through")
	season_total = conditions.get("season_total_in") or 0.0

	if through_str:
		through_date = date.fromisoformat(through_str)
		if through_date < season_start:
			season_total = 0.0  # new season since we last accumulated
			delta_start = season_start
		else:
			delta_start = through_date + timedelta(days=1)
	else:
		season_total = 0.0
		delta_start = season_start

	through = through_str or season_start.isoformat()
	if delta_start <= today:
		delta_rows = openmeteo_client.fetch_daily_snow(lat, lon, elevation_m, delta_start, today)
		delta_total = sum(r["snowfall_in"] for r in delta_rows if r["snowfall_in"] is not None)
		season_total += delta_total
		through = today.isoformat()

	resort["conditions"] = {
		**recent,
		"season_total_in": round(season_total, 1),
		"season_total_through": through,
		"source": "open-meteo",
		"updated_at": utcnow().isoformat(),
	}
	return True


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("--force", action="store_true", help="Refresh regardless of staleness")
	parser.add_argument("--only", metavar="SLUG", help="Refresh only this resort")
	parser.add_argument("--dry-run", action="store_true", help="Show what would change, write nothing")
	args = parser.parse_args()

	LOCK_PATH.touch(exist_ok=True)
	with open(LOCK_PATH, "r+", encoding="utf-8") as lock_file:
		try:
			fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except OSError:
			print("Another update_resorts.py/add_resort.py run is already in progress; exiting quietly.")
			return

		try:
			data = load_reports()
			resorts = data.get("resorts", [])

			if args.only:
				resorts = [r for r in resorts if r["slug"] == args.only]
				if not resorts:
					print(f"No resort with slug {args.only!r} found in {REPORTS_JSON.name}.")
					return

			needs_terrain = args.force or any(
				is_stale((r.get("terrain") or {}).get("updated_at"), TERRAIN_MAX_AGE) for r in resorts
			)
			ski_areas = None
			if needs_terrain:
				print("fetching terrain dataset from openskistats.org...")
				SKI_AREAS_CACHE.parent.mkdir(parents=True, exist_ok=True)
				ski_areas = openskistats_client.download_ski_areas(SKI_AREAS_CACHE)

			changed = False
			total = len(resorts)
			for index, resort in enumerate(resorts, start=1):
				print(f"[{index}/{total}] {resort['slug']}:")
				resort_changed = False
				if ski_areas is not None and refresh_terrain(resort, ski_areas, args.force):
					print("  terrain refreshed")
					resort_changed = True
				if refresh_conditions(resort, args.force):
					print("  conditions refreshed")
					resort_changed = True
				if not resort_changed:
					print("  up to date")
				changed = changed or resort_changed

			if not changed:
				print("Nothing stale; nothing to do.")
				return

			if args.dry_run:
				print("--dry-run: not writing", REPORTS_JSON.name)
				return

			json_store.write_json_atomic(REPORTS_JSON, data)
			print(f"wrote {REPORTS_JSON}")
		finally:
			fcntl.flock(lock_file, fcntl.LOCK_UN)


if __name__ == "__main__":
	main()

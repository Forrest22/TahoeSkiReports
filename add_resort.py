#!/usr/bin/env python3
"""Semi-automated onboarding for a new resort. Searches openskistats.org for
candidates matching a name, shows their stats so a human can pick the right
one -- this is NOT fully automated on purpose: this session found real
duplicate/stub entries in the openskistats data (e.g. two "Heavenly" entries,
one with real stats but no website, one with the right website but every
stat null) that name-matching alone can't safely disambiguate.

Usage:
    python3 add_resort.py "Palisades Tahoe"
"""

import argparse
import fcntl
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR / "src"))

import json_store  # noqa: E402
import openskistats_client  # noqa: E402
import update_resorts  # noqa: E402  (reuses REPORTS_JSON, load_reports, refresh_terrain/conditions, the lock path)


def slugify(name):
	return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def printCandidate(index, candidate, existingIds):
	notes = []
	if candidate["is_stub"]:
		notes.append("stub -- no terrain data")
	if candidate["ski_area_id"] in existingIds:
		notes.append("ALREADY ADDED")
	noteStr = f" ({', '.join(notes)})" if notes else ""

	print(f"  [{index}] {candidate['ski_area_name']}{noteStr}")
	print(f"      region: {candidate.get('region')}, locality: {candidate.get('locality')}")
	print(f"      runs: {candidate.get('run_count')}, lifts: {candidate.get('lift_count')}, "
		f"vertical drop: {candidate.get('vertical_drop')}m")
	print(f"      websites: {candidate.get('ski_area_websites')}")
	print(f"      openskistats_id: {candidate['ski_area_id']}")
	print()


def run(query, prompt=input):
	data = update_resorts.load_reports()
	existingSlugs = {r["slug"] for r in data["resorts"]}
	existingIds = {r["openskistats_id"] for r in data["resorts"]}

	update_resorts.SKI_AREAS_CACHE.parent.mkdir(parents=True, exist_ok=True)
	skiAreas = openskistats_client.download_ski_areas(update_resorts.SKI_AREAS_CACHE)
	candidates = openskistats_client.search_candidates(query, skiAreas)

	if not candidates:
		print(f"No candidates found for {query!r}.")
		return None

	print(f"Found {len(candidates)} candidate(s) for {query!r}:\n")
	for index, candidate in enumerate(candidates):
		printCandidate(index, candidate, existingIds)

	choice = prompt(f"Pick a candidate [0-{len(candidates) - 1}], or blank to cancel: ").strip()
	if not choice:
		print("Cancelled.")
		return None
	try:
		chosen = candidates[int(choice)]
	except (ValueError, IndexError):
		print("Invalid choice, cancelled.")
		return None

	if chosen["ski_area_id"] in existingIds:
		print(f"openskistats_id {chosen['ski_area_id']} is already tracked; nothing to do.")
		return None

	defaultSlug = slugify(chosen["ski_area_name"])
	slug = prompt(f"Slug for this resort [{defaultSlug}]: ").strip() or defaultSlug
	if slug in existingSlugs:
		print(f"Slug {slug!r} is already in use; pick a different one and re-run.")
		return None

	displayName = prompt(f"Display name [{chosen['ski_area_name']}]: ").strip() or chosen["ski_area_name"]

	img = prompt("Background image filename in static/ (blank for none yet): ").strip() or None
	if img and not (BASE_DIR / "static" / img).exists():
		print(f"WARNING: static/{img} doesn't exist yet -- the site will show a placeholder until you add it.")

	newResort = {"slug": slug, "name": displayName, "img": img,
		"openskistats_id": chosen["ski_area_id"], "terrain": None, "conditions": None}
	update_resorts.refresh_terrain(newResort, skiAreas, force=True)
	update_resorts.refresh_conditions(newResort, force=True)

	data["resorts"].append(newResort)
	json_store.write_json_atomic(update_resorts.REPORTS_JSON, data)
	print(f"Added {displayName!r} as {slug!r}. Wrote {update_resorts.REPORTS_JSON}.")
	return newResort


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	parser.add_argument("query", help='Resort name to search for, e.g. "Palisades Tahoe"')
	args = parser.parse_args()

	update_resorts.LOCK_PATH.touch(exist_ok=True)
	with open(update_resorts.LOCK_PATH, "r+", encoding="utf-8") as lockFile:
		try:
			fcntl.flock(lockFile, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except OSError:
			print("Another update_resorts.py/add_resort.py run is already in progress; exiting quietly.")
			return
		try:
			run(args.query)
		finally:
			fcntl.flock(lockFile, fcntl.LOCK_UN)


if __name__ == "__main__":
	main()

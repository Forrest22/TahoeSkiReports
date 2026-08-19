"""Client for openskistats.org's public ski-areas dataset.

https://openskistats.org/data/ski-areas.json -- ~6,000 ski areas, static
terrain/geometry stats (run/lift counts, vertical drop, elevations, compass
orientation), no live conditions. No auth required.

Deliberately dumb: downloads/caches the raw dataset and does simple
candidate matching. Staleness policy (when to re-download) lives in
update_resorts.py, not here, so that policy stays testable/overridable in
one place.
"""

import json
from pathlib import Path
from urllib.parse import urlparse

import http_client

SKI_AREAS_URL = "https://openskistats.org/data/ski-areas.json"


def download_ski_areas(cache_path):
	"""Return the ski_areas list, using a locally cached copy when the
	upstream hasn't changed (conditional GET via ETag) so a routine refresh
	doesn't re-pull ~7MB for nothing."""
	cache_path = Path(cache_path)
	meta_path = cache_path.with_suffix(cache_path.suffix + ".meta.json")

	headers = {}
	if cache_path.exists() and meta_path.exists():
		try:
			meta = json.loads(meta_path.read_text(encoding="utf-8"))
		except (json.JSONDecodeError, OSError):
			meta = {}
		if meta.get("etag"):
			headers["If-None-Match"] = meta["etag"]

	response = http_client.get(SKI_AREAS_URL, headers=headers)

	if response.status_code == 304 and cache_path.exists():
		return json.loads(cache_path.read_text(encoding="utf-8"))["ski_areas"]

	response.raise_for_status()
	payload = response.json()

	cache_path.parent.mkdir(parents=True, exist_ok=True)
	cache_path.write_text(json.dumps(payload), encoding="utf-8")
	etag = response.headers.get("ETag")
	if etag:
		meta_path.write_text(json.dumps({"etag": etag}), encoding="utf-8")

	return payload["ski_areas"]


def _is_stub(ski_area):
	"""No terrain data at all -- e.g. the degenerate duplicate "Heavenly Ski
	Resort" entry (correct website, but every stat null/zero) found this
	session alongside the real "Heavenly Mountain Resort" entry."""
	return not ski_area.get("run_count") and not ski_area.get("lift_count")


def search_candidates(query, ski_areas):
	"""Case-insensitive substring match against ski_area_name. Returns
	matches with an is_stub flag attached so callers (add_resort.py) can
	warn a human off picking a degenerate entry, rather than filtering stubs
	out silently -- a stub might still be the *only* match for a resort not
	otherwise in the dataset, which is itself useful to know."""
	query_lower = query.lower()
	matches = [a for a in ski_areas if query_lower in (a.get("ski_area_name") or "").lower()]
	for match in matches:
		match["is_stub"] = _is_stub(match)
	return matches


def get_by_id(ski_area_id, ski_areas):
	for area in ski_areas:
		if area.get("ski_area_id") == ski_area_id:
			return area
	return None


def website_domains(ski_area):
	domains = set()
	for url in ski_area.get("ski_area_websites") or []:
		try:
			domain = urlparse(url).netloc.lower().removeprefix("www.")
		except ValueError:
			continue
		if domain:
			domains.add(domain)
	return domains

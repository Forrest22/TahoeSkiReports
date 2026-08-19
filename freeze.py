"""Renders the live Flask app's real templates to a static site in docs/, which
GitHub Pages serves directly from master (Settings -> Pages -> Deploy from a branch
-> master / docs). Because it drives the same routes and templates the running app
uses, the published demo can't drift from the actual site.

Usage: python3 freeze.py
Then commit the regenerated docs/ alongside whatever template or
demo-reports.json change prompted the rebuild.
"""

import os
import re
import shutil
import tempfile
from pathlib import Path

# Must be set before importing reports, since reports.py reads this at import
# time. There's no separate "offline" toggle anymore -- reports.py never
# fetches anything live regardless (see update_resorts.py), so the only
# thing left to select is which cached file to read.
os.environ["SNOW_REPORTS_DEMO"] = "1"

import reports  # noqa: E402  (import after env vars are set, see above)

BASE_DIR = Path(__file__).resolve().parent
DOCS_DIR = BASE_DIR / "docs"

def discoverPages():
	"""route -> output filename, derived from reports.py's actual static (no URL
	argument) routes rather than hardcoded here, so this list can't silently
	drift from the live app's (e.g. a new route added to reports.py with no
	matching entry here). /resort/<resortName> is dynamic and deliberately
	excluded — see discoverResortPages() below for how those pages are found
	instead.

	/home is the one genuine content-duplicate (identical to "/", no
	path-dependent behavior) and is excluded explicitly rather than inferred
	from routing structure — also because Werkzeug doesn't guarantee iteration
	order, so which of "/"/"/home" would "win" an endpoint-based dedup isn't
	even deterministic.
	"""
	pages = {}
	for rule in reports.app.url_map.iter_rules():
		if rule.endpoint == "static":
			continue
		if rule.arguments or "GET" not in rule.methods:
			continue  # dynamic routes (e.g. /resort/<resortName>) go through discoverResortPages()
		path = rule.rule
		if path == "/home":
			continue
		pages[path] = "index.html" if path == "/" else path.strip("/") + ".html"
	return pages

def discoverResortPages():
	"""/resort/<name> -> <name>.html, one per resort in the demo dataset.

	Can't come from url_map (the route has a dynamic segment, so Werkzeug has
	no list of valid values), so enumerate from the same data source
	reports.py itself resolves resort names against — reports.loadReports(),
	which under SNOW_REPORTS_DEMO (set above) reads demo-reports.json. This is
	what keeps a resort added to demo-reports.json from silently missing its
	page here, the dynamic-route counterpart to discoverPages().
	"""
	notTheDB = reports.loadReports()
	return {
		f"/resort/{resort['slug']}": f"{resort['slug']}.html"
		for resort in notTheDB["resorts"]
	}

# route -> output filename
PAGES = {**discoverPages(), **discoverResortPages()}

# GitHub Pages serves this repo from https://forrest22.github.io/TahoeSkiReports/,
# a subpath, so root-absolute links/asset URLs (as Flask's url_for emits) need to
# become relative before they'll resolve correctly there. /home isn't in PAGES
# (it's a duplicate alias of "/", skipped above so it doesn't render a redundant
# home.html) but a link to it should still resolve, hence the explicit addition.
ROUTE_TO_FILE = {**PAGES, "/home": "index.html"}

def rewriteLinks(html):
	def replaceHref(match):
		attr, quote, path = match.group(1), match.group(2), match.group(3)
		if path.startswith("//"):
			return match.group(0)  # protocol-relative URL (e.g. a CDN) -- external, leave as-is
		if path.startswith("/static/"):
			return f'{attr}={quote}{path[1:]}{quote}'
		if path in ROUTE_TO_FILE:
			return f'{attr}={quote}{ROUTE_TO_FILE[path]}{quote}'
		# An unrecognized root-absolute URL means some page links to a route this
		# script doesn't know about -- neither a static route (discoverPages())
		# nor a resort in demo-reports.json (discoverResortPages()). On the Pages
		# subpath that ships as a silent 404, so fail the build instead of
		# publishing a broken link.
		raise RuntimeError(
			f'freeze.py: unrecognized root-absolute URL {attr}={quote}{path}{quote}. '
			f"Add its route to PAGES/ROUTE_TO_FILE, or fix the template."
		)

	# Matches both "..." and '...' attribute quoting.
	return re.sub(r'(href|src)=(["\'])(/[^"\']*)\2', replaceHref, html)

def freeze():
	# Build into a temp dir and only swap it into place once every page has
	# rendered successfully — docs/ is the committed, published site, so a
	# broken template must never leave it half-deleted or half-written.
	#
	# dir=BASE_DIR (not the tempfile default of /tmp, possibly a different
	# filesystem) matters: shutil.move() below can only do a true atomic
	# rename when source and destination share a filesystem. Cross-filesystem,
	# it silently falls back to copy+delete, and since the old docs/ is
	# already removed by then, an interruption mid-copy (crash, Ctrl-C,
	# ENOSPC) would leave docs/ missing or partial with no way back but git.
	tempDir = Path(tempfile.mkdtemp(prefix="tahoe-freeze-", dir=BASE_DIR))
	try:
		writtenFilenames = {}  # filename -> route that claimed it, to catch collisions
		client = reports.app.test_client()
		for route, filename in PAGES.items():
			if filename in writtenFilenames:
				raise RuntimeError(
					f"freeze.py: both {writtenFilenames[filename]!r} and {route!r} "
					f"want to write {filename!r}. One would silently overwrite the "
					f"other in docs/ -- rename one of them."
				)
			writtenFilenames[filename] = route

			response = client.get(route)
			if response.status_code != 200:
				raise RuntimeError(
					f"freeze.py: GET {route} returned {response.status_code}, expected 200. "
					f"Fix the template/route before publishing."
				)
			html = rewriteLinks(response.get_data(as_text=True))
			(tempDir / filename).write_text(html, encoding="utf-8")
			print(f"wrote {filename} ({route})")

		shutil.copytree(BASE_DIR / "static", tempDir / "static")
		(tempDir / ".nojekyll").touch()

		# tempfile.mkdtemp() creates its directory 0700 (private scratch space
		# by design), and shutil.move()'s same-filesystem rename preserves that
		# mode -- so without this, docs/ itself would end up unreadable by
		# anyone but this user, unlike docs/static (a fresh copytree, normal
		# perms). Only the top-level dir needs fixing; everything under it was
		# written fresh with normal modes.
		if DOCS_DIR.exists():
			shutil.rmtree(DOCS_DIR)
		shutil.move(str(tempDir), str(DOCS_DIR))
		os.chmod(DOCS_DIR, 0o755)
		print(f"froze site to {DOCS_DIR}")
	except Exception:
		shutil.rmtree(tempDir, ignore_errors=True)
		raise

if __name__ == "__main__":
	freeze()

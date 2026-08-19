import json
import os
import sys
from pathlib import Path

from flask import Flask, render_template, abort

BASE_DIR = Path(__file__).resolve().parent
REPORTS_JSON = BASE_DIR / "reports.json"
# Committed, frozen sample data for the published GitHub Pages demo. Never
# written by anything in this app -- reports.json is the live, locally
# refreshed cache (written only by update_resorts.py/add_resort.py, run by
# hand, never by a web request); demo-reports.json only changes when someone
# deliberately updates it. This is also the bootstrap seed update_resorts.py
# uses on a fresh checkout where reports.json doesn't exist yet.
DEMO_REPORTS_JSON = BASE_DIR / "demo-reports.json"

sys.path.insert(0, str(BASE_DIR / "src"))
import json_store  # noqa: E402

# Set by freeze.py only: switches the data source to DEMO_REPORTS_JSON and
# shows a "this is a static snapshot" banner on the published GitHub Pages
# demo. Ordinary local dev reads plain reports.json.
DEMO = os.environ.get("SNOW_REPORTS_DEMO") == "1"

app = Flask(__name__)
# app.config["SERVER_NAME"] = 'tahoeskireports.forrestthe.dev:5000'

@app.context_processor
def injectDemoFlag():
	return {"demo": DEMO}

_COMPASS_POINTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]

@app.template_filter("compass_label")
def compassLabel(bearingDegrees):
	"""16.2 -> "N", 200.0 -> "SW", etc. -- the openskistats compass-orientation
	stats (bearing_mean and friends) are far more readable as a direction than
	as a raw float like 39.2."""
	if bearingDegrees is None:
		return None
	index = round(bearingDegrees / 45) % 8
	return _COMPASS_POINTS[index]

@app.template_filter("meters_to_feet")
def metersToFeet(meters):
	if meters is None:
		return None
	return round(meters * 3.28084)

def loadReports():
	"""Read the current resort data. There is no live fetch here at all --
	every value on the page is whatever update_resorts.py/add_resort.py last
	wrote to reports.json (or demo-reports.json under SNOW_REPORTS_DEMO). If
	reports.json is missing or corrupt, fall back to demo-reports.json rather
	than 500ing every route -- this is also what makes a fresh checkout with
	no reports.json yet work out of the box."""
	sourceFile = DEMO_REPORTS_JSON if DEMO else REPORTS_JSON
	try:
		return json_store.load_json(sourceFile)
	except (OSError, json.JSONDecodeError) as e:
		if sourceFile == DEMO_REPORTS_JSON:
			raise  # demo-reports.json itself is broken -- nothing left to fall back to
		print(f"Could not load {sourceFile.name} ({e}); falling back to {DEMO_REPORTS_JSON.name}")
		return json_store.load_json(DEMO_REPORTS_JSON)

@app.route('/')
@app.route('/home')
def home():
	return render_template('home.html', resorts=loadReports(), title="Home")

@app.route('/compare')
def compare():
	return render_template('compare.html', resorts=loadReports(), title="Compare")

@app.route('/resort/<slug>')
def viewResort(slug):
	data = loadReports()
	matchedResort = next((r for r in data["resorts"] if r["slug"] == slug), None)

	if matchedResort is None:
		abort(404)

	return render_template('viewResort.html', resort=matchedResort)

@app.route('/about')
def about():
	return render_template('about.html', title="About")

if __name__ == '__main__':
	app.run(debug=False)

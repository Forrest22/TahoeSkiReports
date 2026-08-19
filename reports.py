import json
import os
import signal
import sys
from datetime import date, datetime
from pathlib import Path

from flask import Flask, render_template, url_for, abort

BASE_DIR = Path(__file__).resolve().parent
REPORTS_JSON = BASE_DIR / "reports.json"
# Committed, frozen sample data for the published GitHub Pages demo — never
# written by the live scraper, unlike reports.json (which updateReports()
# rewrites on every successful background scrape). Using reports.json for the
# demo would mean docs/ silently drifts out of sync every time the live app
# happens to run a scrape, making "regenerate docs/ when the data changes" an
# unenforceable rule; demo-reports.json only changes when someone deliberately
# updates it.
DEMO_REPORTS_JSON = BASE_DIR / "demo-reports.json"

sys.path.insert(0, str(BASE_DIR / "src"))

def writeJsonAtomic(path, data):
	"""Write JSON to `path` without ever leaving it truncated/partial for a
	concurrent reader. A plain open(path, "w") truncates immediately and then
	streams the dump, so a request reading `path` in that window can get a
	half-written file and crash with a JSONDecodeError. Writing to a sibling
	temp file and os.replace()-ing it into place is atomic on POSIX -- readers
	always see either the old, complete file or the new, complete one."""
	tmpPath = path.with_suffix(path.suffix + ".tmp")
	with open(tmpPath, "w", encoding="utf-8") as jsonFile:
		json.dump(data, jsonFile)
	os.replace(tmpPath, path)

# If set, updateReports() always serves cached JSON as-is and never imports
# reportscanner or forks a scrape. Used for local dev without Firefox/Selenium
# installed, and by freeze.py to build the static demo site.
OFFLINE = os.environ.get("TAHOE_OFFLINE") == "1"

# Set by freeze.py only: switches the offline data source to DEMO_REPORTS_JSON
# and shows a "this is a static snapshot" banner on the published GitHub Pages
# demo. Distinct from OFFLINE, which is also used for ordinary local dev
# without Firefox installed (and reads plain reports.json).
DEMO = os.environ.get("TAHOE_DEMO") == "1"

app = Flask(__name__)
# app.config["SERVER_NAME"] = 'tahoeskireports.forrestthe.dev:5000'

# updateReports() forks a background scrape and never waits on it. Without
# this, every fork (success or failure) becomes a zombie for the server's
# lifetime — confirmed the hard way earlier in this repo's history, when an
# already-running instance leaked hundreds of processes over ~12 minutes.
# SIG_IGN tells the kernel to reap children automatically instead.
signal.signal(signal.SIGCHLD, signal.SIG_IGN)

@app.context_processor
def injectDemoFlag():
	return {"demo": DEMO}

global notTheDB
notTheDB = {
	"resorts": [],
	# Epoch, not "now": an unset/never-updated last_updated_time must read as stale
	# so the first request triggers a scrape, not skip one.
	"last_updated_time": "1970-01-01T00:00:00"
}

# with open("reports.json", "r") as jsonfile:
# 	notTheDB = json.load(jsonfile)

def lastUpdatedHoursAgo():
	global notTheDB
	try:
		lastUpdated = datetime.fromisoformat(notTheDB["last_updated_time"])
		elapsedHours = (datetime.now() - lastUpdated).total_seconds() / 3600
		print(elapsedHours)
		return elapsedHours
	except Exception as e:
		# Malformed/missing timestamp must count as stale (not "fresh forever"),
		# so a scrape gets attempted instead of the bad data sticking around.
		print(f"Error checking time, treating as stale: {e}")
		return float("inf")

# get the report each day, store it
# then get the latest report and send it in home
# updates reports of resorts if old, async
def updateReports():
	global notTheDB

	if OFFLINE:
		sourceFile = DEMO_REPORTS_JSON if DEMO else REPORTS_JSON
		with open(sourceFile, "r") as jsonFile:
			notTheDB = json.load(jsonFile)
		return notTheDB

	if lastUpdatedHoursAgo() > 4:
		# Gets current nodb values
		with open(REPORTS_JSON, "r") as jsonFile:
			notTheDB = json.load(jsonFile)

		# Forks updating db to not hold up request
		pid = os.fork()

		if pid == 0:
			print("Starting background update.")

			# Get the most recent report, update last_updated_time
			try:
				# Imported lazily, and inside the try: reportscanner needs
				# Selenium/Firefox, which offline dev and the static-site freeze
				# shouldn't require. It must stay inside this try — if the import
				# itself fails, the except below is what makes this child exit
				# instead of falling through to become a second, duplicate server
				# on the socket it inherited from the parent's fork().
				import reportscanner

				latestReports = reportscanner.getMostRecentReports()
				notTheDB["last_updated_time"] = datetime.now().isoformat()
				# For each resort we have data for, push its old latest_report onto
				# the history and install the new one. reportscanner can return a
				# partial dict (it skips a resort whose markup broke rather than
				# failing the whole scrape) -- thisResort not in latestReports means
				# "nothing new this cycle", not an error, so that resort just keeps
				# its existing data instead of raising.
				for resort in notTheDB["resorts"]:
					thisResort = resort["name"]
					if thisResort not in latestReports:
						print(f"No fresh data for {thisResort} this cycle; keeping previous report.")
						continue
					print("Getting report for " + thisResort)
					resort["reports"].insert(0, resort["latest_report"])
					resort["latest_report"] = latestReports[thisResort]

				writeJsonAtomic(REPORTS_JSON, notTheDB)

				print("Background update complete.")
				os._exit(0)
			except Exception as e:
				# Exit non-zero: last_updated_time is left untouched on failure,
				# so a 0 exit here (looking like success) would leave the app
				# re-forking a full scrape on every request forever, since
				# lastUpdatedHoursAgo() would keep reporting the same stale time.
				print(f"Error occurred updating: {e}")
				os._exit(1)

	else:
		with open(REPORTS_JSON, "r") as jsonFile:
			notTheDB = json.load(jsonFile)

	return notTheDB

@app.route('/')
@app.route('/home')
def home():
	global notTheDB

	notTheDB = updateReports()
	# print(notTheDB)
	return render_template('home.html', resorts=notTheDB, title="Home")

@app.route('/compare')
def compare():
	global notTheDB
	notTheDB = updateReports()
	return render_template('compare.html', resorts=notTheDB, title="Compare")

@app.route('/resort/<resortName>')
def viewResort(resortName):
	global notTheDB
	notTheDB = updateReports()

	resortName = resortName.capitalize()
	matchedResort = None
	for resort in notTheDB["resorts"]:
		if resort["name"] == resortName:
			matchedResort = resort
			break

	if matchedResort is None:
		abort(404)

	return render_template('viewResort.html', resort=matchedResort)

@app.route('/about')
def about():
	return render_template('about.html',title="About")

if __name__ == '__main__':
	# Loads initial data
	with open(REPORTS_JSON, "r") as jsonFile:
		notTheDB = json.load(jsonFile)

	# Updates the reports
	notTheDB = updateReports()

	app.run(debug=False)

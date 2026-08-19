import argparse
import os
from datetime import date, datetime

from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.firefox.options import Options

heavenly = "https://www.skiheavenly.com/"
kirkwood = "https://www.kirkwood.com/"
northstar = "https://www.northstarcalifornia.com/"

snowAndWeatherReports = "the-mountain/mountain-conditions/snow-and-weather-report.aspx"
terrainAndLiftStatus = "the-mountain/mountain-conditions/terrain-and-lift-status.aspx"

resorts = {
	'Heavenly': heavenly,
	'Kirkwood': kirkwood,
	'Northstar': northstar
}

def getMostRecentReports(dumpHtmlDir=None, headless=True):
	options = Options()
	if headless:
		options.add_argument("-headless")
	# No executable_path/geckodriver path needed: Selenium Manager (bundled since
	# Selenium 4.6) downloads and caches the matching geckodriver automatically.
	driver = webdriver.Firefox(options=options)

	reports = {}

	try:
		for resort in resorts:
			# One resort's markup breaking (parseSnowPage/parseLiftPage print the
			# specific selector that failed) shouldn't cost us the other two —
			# skip just this resort and keep going.
			try:
				page = getPage(driver, resorts[resort] + snowAndWeatherReports)
				dumpHtml(dumpHtmlDir, resort, "snow", page)
				thisReport = parseSnowPage(page, resort)

				page = getPage(driver, resorts[resort] + terrainAndLiftStatus)
				dumpHtml(dumpHtmlDir, resort, "lift", page)
				thisReport.update(parseLiftPage(page, resort))
			except Exception as e:
				# The parse functions print their own diagnostic before re-raising,
				# but a failure in getPage() (e.g. a Selenium timeout/driver crash)
				# reaches this except with nothing printed yet -- include {e} here
				# so the message is self-contained regardless of where it came from.
				print(f"Skipping {resort}: failed to fetch or parse its report ({e}).")
				continue

			reports[resort] = thisReport
	finally:
		# quit() (not close()) tears down the whole browser session, including the
		# geckodriver process it spawned. close() only closes the current window and
		# leaves both processes running.
		driver.quit()

	return reports

def dumpHtml(dumpHtmlDir, resort, pageLabel, html):
	if not dumpHtmlDir:
		return
	os.makedirs(dumpHtmlDir, exist_ok=True)
	path = os.path.join(dumpHtmlDir, f"{resort.lower()}-{pageLabel}.html")
	with open(path, "w", encoding="utf-8") as f:
		f.write(html)

def getPage(driver, site):
	driver.get(site)
	return driver.page_source

def parseSnowPage(page, resort):
	report = {
		"resort": resort,
		"day": None,
		"two_day": None,
		"seven_day": None,
		"snow_depth": None,
		"season_total": None,
		"last_updated_date": str(date.today()),
		"last_updated_time": datetime.now().strftime("%H:%M"),
		"units": "in.",
	}

	# Parse page with bs4
	soup = BeautifulSoup(page, 'html.parser')
	snowMeasurements = soup.find_all("h5", {"class": "snow_report__metrics__measurement c78__total1--v1"})

	# Get info from each section
	if report["resort"] != "Heavenly":
		try:
			report["day"] = int((snowMeasurements[1].get_text().split("in")[0]))
			report["two_day"] = int((snowMeasurements[2].get_text().split("in")[0]))
			report["seven_day"] = int((snowMeasurements[3].get_text().split("in")[0]))
			report["snow_depth"] = int((snowMeasurements[4].get_text().split("in")[0]))
			report["season_total"] = int((snowMeasurements[5].get_text().split("in")[0]))
		except Exception as e:
			print(f"Failed to parse snow report for {resort}: expected snow_report__metrics__measurement "
				f"elements were not found or didn't match ({e}). The resort's page markup may have changed.")
			raise
	else:
		try:
			report["day"] = int((snowMeasurements[0].get_text().split("in")[0]))
			report["two_day"] = int((snowMeasurements[1].get_text().split("in")[0]))
			report["seven_day"] = int((snowMeasurements[2].get_text().split("in")[0]))
			report["snow_depth"] = int((snowMeasurements[3].get_text().split("in")[0]))
			report["season_total"] = int((snowMeasurements[4].get_text().split("in")[0]))
		except Exception as e:
			print(f"Failed to parse snow report for {resort}: expected snow_report__metrics__measurement "
				f"elements were not found or didn't match ({e}). The resort's page markup may have changed.")
			raise
	return report

def parseLiftPage(page, resort):
	report = {
		"resort": resort,
		"open_acres": None,
		"lifts_open": None,
	}

	# Parse page with bs4
	soup = BeautifulSoup(page, 'html.parser')
	liftTerrainStatus = soup.find_all("span", {"class": "c118__number1--v1"})

	# Get terrain and lift information
	if report["resort"] == "Kirkwood":
		report["open_acres"] = 2300
		report["lifts_open"] = 10
	else:
		try:
			report["open_acres"] = int(liftTerrainStatus[0].get_text().replace(",", ""))
			report["lifts_open"] = int(liftTerrainStatus[1].get_text().replace(",", ""))
		except Exception as e:
			print(f"Failed to parse lift/terrain status for {resort}: expected c118__number1--v1 "
				f"elements were not found or didn't match ({e}). The resort's page markup may have changed.")
			raise
	return report

if __name__ == '__main__':
	parser = argparse.ArgumentParser(description="Scan resort sites for the latest snow/lift reports.")
	parser.add_argument("--dump-html", metavar="DIR", default=None,
		help="Write each fetched page's HTML to DIR before parsing, for debugging selector breakage.")
	parser.add_argument("--no-headless", action="store_true",
		help="Show the browser window instead of running headless. Useful alongside --dump-html "
			"for watching what a resort's page actually does before it's parsed.")
	args = parser.parse_args()
	getMostRecentReports(dumpHtmlDir=args.dump_html, headless=not args.no_headless)

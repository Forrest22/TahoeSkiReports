Hi this is Forrest. I made this website to keep tabs on snow conditions because I'm a ski bum. :)

Live example (static snapshot, frozen data): <https://forrest22.github.io/TahoeSkiReports/>

SETUP:

Requires Python 3.10+.

1. Create and activate a virtual environment: `python3 -m venv .venv && source .venv/bin/activate`
   (on Windows: `.venv\Scripts\activate`).
2. Run `pip install -r requirements.txt` to install all necessary modules.
3. Run `python3 update_resorts.py` to fetch real terrain and snow data into `reports.json`
   (a locally-refreshed cache, not committed — see DATA below).
4. Run `python3 reports.py` to start the app at <http://127.0.0.1:5000>.

`.venv/` is gitignored — recreate it with the steps above in any fresh checkout. If you skip
step 3, the app falls back to serving the committed `demo-reports.json` snapshot instead of
500ing, so it still works out of the box — just with the frozen demo data.

DATA:

This site has no scraper and never calls anything live from a web request. All resort data
comes from two free, no-auth-required public APIs:

- [openskistats.org](https://openskistats.org/) — static terrain stats (runs, lifts, vertical
  drop, elevation, compass orientation of runs), sourced from OpenStreetMap via OpenSkiMap.
- [Open-Meteo](https://open-meteo.com/) — recent snowfall and snow depth, modeled from
  weather data at each resort's coordinates (not an official resort-reported measurement).

`python3 update_resorts.py` is the only thing that ever calls those APIs. Run it by hand
whenever you want fresh data — it is never triggered by a request and never scheduled, on
purpose, so as not to spam two free services. It writes to `reports.json`, which
`reports.py` just reads. Useful flags: `--force` (ignore staleness), `--only <slug>`
(refresh one resort), `--dry-run` (show what would change, write nothing).

`python3 add_resort.py "Resort Name"` adds a new resort: it searches openskistats' dataset
for name matches, shows you their stats, and asks you to confirm which one before writing
anything — openskistats' data has real duplicate/stub entries (see KNOWN ISSUES), so this
is deliberately not fully automatic.

STATIC DEMO:

`python3 freeze.py` renders the real templates into `docs/`, which is what GitHub Pages
publishes from `master`. `docs/` is committed, not hand-edited — regenerate it and include
it in the same commit whenever a template or `demo-reports.json` changes.

The demo's data comes from `demo-reports.json`, a snapshot committed separately from
`reports.json` (which is gitignored — see DATA above) and only updated by hand, deliberately,
when you want the published demo's numbers to change. Nothing regenerates it automatically;
this is meant as a demo of the Flask app, not a live service.

KNOWN ISSUES:

- openskistats' dataset has duplicate/stub entries for some resorts (e.g. two "Heavenly"
  entries — one with real stats but no listed website, one with the correct website but
  every stat null). `add_resort.py` labels stubs and requires explicit confirmation so you
  don't pick the wrong one by accident.
- Season-total snowfall accumulates incrementally each run of `update_resorts.py` rather
  than being recomputed from scratch — cheaper, but a missed run or an upstream data
  correction leaves it silently wrong until the next full season reset (Oct 1).
- Open-Meteo's numbers are modeled from weather-station data at each resort's coordinates,
  not an official resort-reported measurement, and may disagree with what the resort itself
  publishes.

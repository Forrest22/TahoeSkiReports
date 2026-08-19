Hi this is Forrest. I made this website to keep tabs on the tahoe skiing because I'm a ski bum. :)

Live example (static snapshot, frozen data): <https://forrest22.github.io/TahoeSkiReports/>

SETUP:

Requires Python 3.10+.

1. Create and activate a virtual environment: `python3 -m venv .venv && source .venv/bin/activate`
   (on Windows: `.venv\Scripts\activate`).
2. Run `pip install -r requirements.txt` to install all necessary modules.
3. Run `python3 reports.py` to start the live app at <http://127.0.0.1:5000>. This scrapes
   the resort sites via Selenium, so it needs Firefox installed; geckodriver is
   downloaded and cached automatically by Selenium Manager the first time it runs.

`.venv/` is gitignored — recreate it with the steps above in any fresh checkout.

To develop without Firefox, or to just browse the existing cached data, run with
`TAHOE_OFFLINE=1 python3 reports.py` instead — this serves `reports.json` as-is and
never touches Selenium.

STATIC DEMO:

`python3 freeze.py` renders the real templates into `docs/`, which is what GitHub Pages
publishes from `master`. `docs/` is committed, not hand-edited — regenerate it and
include it in the same commit whenever a template changes, or the published demo will
drift from the source.

The demo's data comes from `demo-reports.json`, a frozen snapshot committed separately
from `reports.json`. This is deliberate: `reports.json` is rewritten by the live app on
every successful background scrape, so if the demo read it directly, the published site
would silently drift out of sync with `docs/` every time the live app happened to run —
making "regenerate docs/ when the data changes" impossible to actually follow. Update
`demo-reports.json` by hand (or copy over a `reports.json` snapshot you like) only when
you deliberately want the demo's numbers to change, then regenerate `docs/`.

KNOWN ISSUES:

- The scraper's CSS selectors in `src/reportscanner.py` (e.g. `c78__total1--v1`,
  `c118__number1--v1`) target the resort sites' 2020 markup and may need re-targeting if
  the sites have been redesigned since.

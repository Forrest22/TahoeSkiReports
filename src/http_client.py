"""Shared HTTP client for the openskistats/Open-Meteo pipeline.

Both upstream APIs are free, volunteer-run services with no API key for
non-commercial use -- this module's job is to be a good citizen of them:
explicit timeouts (so a hung upstream can't stall update_resorts.py
indefinitely), retries with backoff on transient failures, and an
identifying User-Agent so the maintainers can see who's calling and why.

Named http_client.py, not http.py: once src/ is on sys.path (reports.py
already does this), a sibling http.py would shadow Python's stdlib `http`
package -- which `requests` itself depends on internally -- and break in
confusing ways.
"""

import time
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = (
	"SnowReports/1.0 (+https://github.com/Forrest22/TahoeSkiReports; "
	"personal project, low-volume periodic fetches)"
)

# (connect_timeout, read_timeout) in seconds. The ski-areas.json download is
# ~7MB, hence the longer read timeout relative to the small Open-Meteo calls.
DEFAULT_TIMEOUT = (5, 30)

# Minimum seconds between consecutive requests to the same host. This is well
# under Open-Meteo's actual published free-tier limit (600 calls/min) -- our
# whole pipeline is nowhere near that today -- so it's not defending against a
# real ceiling, it's just good manners as the resort list grows over time via
# add_resort.py. openskistats.org has no stated rate limit, but its own README
# asks callers to "run infrequently... downloads persist locally"; the ETag
# caching in openskistats_client.download_ski_areas() is what actually
# satisfies that (one conditional request per run), so this pacing matters
# far more for the several Open-Meteo calls a single resort refresh makes.
DEFAULT_MIN_INTERVAL = 1.0


class RateLimiter:
	"""Minimum delay between consecutive requests to the same host. This is
	the proactive half of being a good citizen of two free/volunteer-run
	APIs; the Retry/backoff below is the reactive half, for when a request
	has already failed.

	Not thread-safe (no lock around _last_call_at) -- fine, not a gap: the
	only callers (update_resorts.py, add_resort.py) are single-threaded
	scripts, and the fcntl lock on reports.json.lock already prevents two
	instances of either from running concurrently, so there is never more
	than one thread touching this dict.

	Doesn't double-count internal retry delay: the Retry adapter below
	retries a *failed* request with backoff entirely inside one
	session.get() call, invisible to this wrapper. _last_call_at is only
	stamped once per logical call, so a request that needed retries (and so
	already took a while) doesn't also get an artificial pacing delay tacked
	on before the next one -- the elapsed wall-clock time from the retries
	themselves already satisfies the minimum interval in that case."""

	def __init__(self, min_interval_seconds=DEFAULT_MIN_INTERVAL):
		self.min_interval = min_interval_seconds
		self._last_call_at = {}

	def wait(self, url):
		host = urlparse(url).netloc
		now = time.monotonic()
		last = self._last_call_at.get(host)
		if last is not None:
			remaining = self.min_interval - (now - last)
			if remaining > 0:
				print(f"  (pacing: waiting {remaining:.1f}s before next request to {host})")
				time.sleep(remaining)
		self._last_call_at[host] = time.monotonic()


def build_session():
	newSession = requests.Session()
	newSession.headers["User-Agent"] = USER_AGENT
	retry = Retry(
		total=3,
		backoff_factor=1.0,
		status_forcelist=[429, 500, 502, 503, 504],
		allowed_methods=["GET"],
	)
	adapter = HTTPAdapter(max_retries=retry)
	newSession.mount("https://", adapter)
	newSession.mount("http://", adapter)
	return newSession


# Shared module-level session and rate limiter -- both client modules import
# these rather than each building their own, so retry/timeout/User-Agent/
# pacing behavior stays uniform and every call site is paced automatically.
session = build_session()
rate_limiter = RateLimiter()


def get(url, params=None, headers=None, timeout=DEFAULT_TIMEOUT):
	"""Raw Response, paced. Use this (not session.get() directly) for calls
	that need response status/headers -- e.g. conditional-GET handling --
	so they still go through the rate limiter."""
	rate_limiter.wait(url)
	return session.get(url, params=params, headers=headers, timeout=timeout)


def get_json(url, params=None, timeout=DEFAULT_TIMEOUT):
	response = get(url, params=params, timeout=timeout)
	response.raise_for_status()
	return response.json()

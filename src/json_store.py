"""Shared JSON read/write helpers for reports.json and demo-reports.json.

Split out so update_resorts.py and add_resort.py (plain scripts) don't need
to import reports.py -- which constructs a Flask app as an import-time side
effect -- just to reuse the atomic-write logic. reports.py imports this too.
"""

import json
import os


def write_json_atomic(path, data):
	"""Write JSON to `path` without ever leaving it truncated/partial for a
	concurrent reader. A plain open(path, "w") truncates immediately and then
	streams the dump, so a request reading `path` in that window can get a
	half-written file and crash. Writing to a sibling temp file and
	os.replace()-ing it into place is atomic on POSIX -- readers always see
	either the old, complete file or the new, complete one."""
	tmp_path = path.with_suffix(path.suffix + ".tmp")
	with open(tmp_path, "w", encoding="utf-8") as f:
		json.dump(data, f, indent=2)
	os.replace(tmp_path, path)


def load_json(path):
	with open(path, "r", encoding="utf-8") as f:
		return json.load(f)

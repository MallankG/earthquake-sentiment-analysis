"""Resume a time-searchable source at the end of the last finished slice. Runs return every saved record."""

import fcntl
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from . import sources

SETTLE = timedelta(minutes=10)  # posts can be indexed a few minutes late; refetch the newest slice next run


def parse(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def progress(path, name):
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='progress'").fetchone():
            return None
        saved = db.execute("SELECT state FROM progress WHERE source=?", (name,)).fetchone()
        return json.loads(saved[0]) if saved else None


def collect(name, adapter, hours, start, end, cap, notes, path, settings=None):
    with path.with_name(f"{path.stem}-{name}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            notes.append(f"{name} is already running in this checkout")
            return
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS progress (source TEXT PRIMARY KEY, state TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS saved (record_id TEXT PRIMARY KEY, source TEXT, payload TEXT)")
            state = progress(path, name) or {"start_utc": start, "covered_until_utc": start,
                                              "last_post_utc": None, "slices": 0, "gaps": [], "settings": settings}
            if state["start_utc"] != start:
                raise ValueError(f"{name} checkpoint starts at {state['start_utc']}; delete it to change the start")
            if state.get("settings") != settings:
                # Searches changed: walk the window again with the new ones. Saved records are kept and deduplicated.
                state = {**state, "covered_until_utc": start, "gaps": [], "settings": settings,
                         "restarts": state.get("restarts", 0) + 1}
                notes.append(f"{name}: search settings changed, collecting the whole window again")
            settled = sources.iso((parse(sources.now()) - SETTLE).isoformat())
            error = None
            try:
                while state["covered_until_utc"] < end:
                    left = state["covered_until_utc"]
                    right = min(end, sources.iso((parse(left) + timedelta(hours=hours)).isoformat()))
                    slice_notes = []  # fresh per slice so a repeated cap is reported for every slice it hits
                    batch = list(adapter(left, right, cap, slice_notes))
                    truncated = [n for n in slice_notes if isinstance(n, str)]
                    latest = max((r["created_at_utc"] for r in batch), default=None)
                    state = {**state, "slices": state["slices"] + 1,
                             "covered_until_utc": right if right <= settled else left,
                             "last_post_utc": max(filter(None, (latest, state["last_post_utc"])), default=None),
                             "gaps": state["gaps"] + ([{"from": left, "to": right, "notes": truncated}]
                                                      if truncated else [])}
                    with db:
                        db.executemany("INSERT OR REPLACE INTO saved VALUES (?, ?, ?)",
                                       [(r["record_id"], name, json.dumps(r)) for r in batch])
                        db.execute("INSERT OR REPLACE INTO progress VALUES (?, ?)", (name, json.dumps(state)))
                    if state["covered_until_utc"] == left:
                        break  # newest slice is not settled yet
            except Exception as exc:
                error = exc
            if state["gaps"]:
                notes.append(f"{name}: {len(state['gaps'])} time slices hit a cap; see checkpoint gaps")
            notes.append({"checkpoint": {k: v for k, v in state.items() if k not in ("gaps", "settings")}
                          | {"capped_slices": state["gaps"][-20:]}})
            yield from (json.loads(p) for (p,) in db.execute("SELECT payload FROM saved WHERE source=?", (name,)))
            if error:
                raise error

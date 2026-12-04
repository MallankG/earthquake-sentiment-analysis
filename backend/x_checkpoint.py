"""Resume X collection at the first unfinished hour and its saved page token."""

import fcntl
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from . import quality, sources


def progress(ledger):
    if not ledger.exists():
        return None
    with closing(sqlite3.connect(ledger)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='x_checkpoint'").fetchone():
            return None
        saved = db.execute("SELECT state FROM x_checkpoint WHERE id=1").fetchone()
        return json.loads(saved[0]) if saved else None


def report(state):
    return {k: v for k, v in state.items() if k not in ("next_token", "settings")} | {
        "search_query": state["settings"][0],
        "current_hour_has_more_pages": bool(state["next_token"]),
        "complete": state["covered_until_utc"] == state["end_utc"],
    }


def can_extend(state, end):
    """A later cutoff is safe unless a saved page token belongs to an hour the new cutoff would widen."""
    if end == state["end_utc"]:
        return True
    hour_end = sources.iso((datetime.fromisoformat(state["covered_until_utc"].replace("Z", "+00:00"))
                            + timedelta(hours=1)).isoformat())
    return end > state["end_utc"] and (not state["next_token"] or hour_end <= state["end_utc"])


def collect(start, end, cap, notes, ledger: Path):
    with ledger.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            notes.append("X is already running in this checkout")
            return
        with closing(sqlite3.connect(ledger)) as db:
            saved = progress(ledger)
            query = saved["settings"][0] if saved and "X_SEARCH_SCOPE" not in os.environ else sources.x_query()
            settings = [query, int(os.getenv("X_MEDIA_PAGE_RESERVE_MILLIDOLLARS", "0"))]
            state = saved or {"start_utc": start, "end_utc": end, "covered_until_utc": start,
                                         "next_token": None, "last_saved_post_utc": None,
                                         "pages_saved": 0, "settings": settings}
            if state["start_utc"] != start or state["settings"] != settings or not can_extend(state, end):
                raise ValueError("X checkpoint search window or settings changed")
            state["end_utc"] = end
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS x_checkpoint (id INTEGER PRIMARY KEY, state TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS x_saved_posts (id TEXT PRIMARY KEY, payload TEXT)")
                db.execute("INSERT OR IGNORE INTO x_checkpoint VALUES (1, ?)", (json.dumps(state),))
                db.execute("UPDATE x_checkpoint SET state=? WHERE id=1", (json.dumps(state),))
            remaining = cap
            error = None
            try:
                while state["covered_until_utc"] < end and remaining:
                    left = state["covered_until_utc"]
                    right = min(end, sources.iso((datetime.fromisoformat(left.replace("Z", "+00:00"))
                                                 + timedelta(hours=1)).isoformat()))

                    def save_page(page, cursor, reservation, cost):
                        nonlocal state, remaining
                        decisions = [quality.classify(r) for r in page]
                        retained = [r for r, q in zip(page, decisions) if q["decision"] != "exclude"]
                        latest = max((r["created_at_utc"] for r in retained), default=None)
                        updated = {**state, "next_token": cursor, "pages_saved": state["pages_saved"] + 1,
                                   "covered_until_utc": left if cursor else right,
                                   "storm_only_discarded": state.get("storm_only_discarded", 0)
                                   + sum(q["reason"] == "storm_only" for q in decisions),
                                   "excluded_posts": state.get("excluded_posts", 0) + len(page) - len(retained),
                                   "last_saved_post_utc": max(filter(None, (latest, state["last_saved_post_utc"])),
                                                              default=None)}
                        with db:
                            db.executemany("INSERT OR IGNORE INTO x_saved_posts VALUES (?, ?)",
                                           [(r["record_id"], json.dumps(r)) for r in retained])
                            db.execute("UPDATE x_checkpoint SET state=? WHERE id=1", (json.dumps(updated),))
                            db.execute("UPDATE reservations SET millidollars=? WHERE rowid=?", (cost, reservation))
                        state = updated
                        remaining -= 1

                    list(sources.x_posts(left, right, remaining, notes, ledger, archive=True,
                                         token=state["next_token"], save_page=save_page, query=query))
                    if state["covered_until_utc"] == left:
                        break
                if remaining == 0 and state["covered_until_utc"] < end:
                    notes.append("X page limit reached")
            except Exception as exc:
                error = exc
            state["stop_reason"] = (
                "Search window complete" if state["covered_until_utc"] == end
                else f"Request failed: {type(error).__name__}" if error
                else notes[-1] if notes
                else "No further progress"
            )
            with db:
                db.execute("UPDATE x_checkpoint SET state=? WHERE id=1", (json.dumps(state),))
            notes.append({"x_checkpoint": report(state)})
            yield from (json.loads(payload) for (payload,) in db.execute("SELECT payload FROM x_saved_posts"))
            if error:
                raise error

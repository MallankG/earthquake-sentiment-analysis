# Los Angeles Earthquake Social Response Study

This project collects and audits public reactions to the November 28, 2026 Los Angeles-area earthquake sequence.

## Quick start

From the repository root, with Python 3.10 or newer:

```sh
python3 -m unittest discover -s backend/tests -v
python3 -m backend.collect
```

The default run attempts USGS, Bluesky and GDELT, with a curated news index as a fallback. Copy `.env.example` to a local `.env` for optional connectors. See the [collector guide](backend/README.md) for X, validation, and media.

## Fixed scope

- Event: USGS `ci41581136`, M5.0, 5 km southwest of Manhattan Beach, California.
- Event origin: 2026-11-28 09:30:29 PST / 2026-11-28 17:30:29 UTC.
- Collection start: 2026-11-28 09:00:00 PST / 2026-11-28 17:00:00 UTC.
- Collection end: the UTC timestamp recorded at the end of each collection run. The final report must state its cutoff.
- Topic: the mainshock, felt shaking, aftershocks, damage, alerts, response, recovery, and public reactions.
- Explicit exclusion: storms, flooding, rain, and weather-only discussion. Mixed posts are retained only when they also contain direct earthquake evidence.
- Data: public, policy-compliant content and engagement snapshots only. No private messages, bypassed access controls, or unofficial scraping that violates platform terms.

"All posts" means all records returned by the approved source APIs that match the documented query, time window, pagination rules, and budget. It cannot mean every post on the internet.

## Planning documents

- [Full project plan](docs/PROJECT_PLAN.md)
- [Sources, queries, access, and costs](docs/DATA_SOURCES_AND_COSTS.md)
- [Canonical data contract](docs/DATA_CONTRACT.md)
- [Analysis, charts, and validation](docs/ANALYSIS_AND_VALIDATION.md)
- [Agent handoff and execution queue](docs/AGENT_HANDOFF.md)
- [Backend boundary](backend/README.md)
- [Frontend boundary](frontend/README.md)

## Current state

The collection and relevance-audit pipeline is implemented. Sentiment modeling, spatial analysis, the frontend and Google Drive publication are downstream milestones. The planning documents describe the target research package.

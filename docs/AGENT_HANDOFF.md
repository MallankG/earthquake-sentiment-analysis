# Agent Handoff

## 1. Read first

Agents must read, in order:

1. `README.md`
2. `docs/PROJECT_PLAN.md`
3. `docs/DATA_SOURCES_AND_COSTS.md`
4. `docs/DATA_CONTRACT.md`
5. `docs/ANALYSIS_AND_VALIDATION.md`

Do not begin paid collection until Phase 0 approvals and X spending limits are confirmed.

The live collector and current commands are documented in [backend/README.md](../backend/README.md). The queue below covers the full research project. Use the current $50 X pilot limit in that guide.

## 2. Execution queue

| ID | Task | Depends on | Acceptance evidence |
| --- | --- | --- | --- |
| GOV-01 | Record IRB/terms/retention decisions | none | Signed decision log |
| SRC-01 | Snapshot USGS mainshock, aftershocks, ShakeMap, DYFI | GOV-01 | Raw manifest, checksums, parsed event table |
| SRC-02 | Validate source credentials with one-record dry runs | GOV-01 | Redacted auth/endpoint report |
| SRC-03 | Run X counts and cost estimate | SRC-02 | Query counts and written allocation under $50 |
| SRC-04 | Collect X with hard stop and cursor manifests | SRC-03 | Coverage/cost reconciliation |
| SRC-05 | Collect Bluesky | SRC-02 | Coverage manifest and raw checksums |
| SRC-06 | Collect Reddit after access approval | SRC-02 | OAuth/rate/deletion compliance evidence |
| SRC-07 | Collect YouTube and reactions | SRC-02 | Quota report and manifest |
| SRC-08 | Collect GDELT news and official-source list | GOV-01 | Deduplicated URL manifest |
| SRC-09 | Collect selected Mastodon instances | GOV-01 | Instance list and known-coverage gaps |
| DAT-01 | Implement schema and raw-to-normalized pipeline | SRC-01 | Schema tests and deterministic rebuild |
| DAT-02 | Implement relevance/storm filters and deduplication | DAT-01 | Attrition report and labeled audit sample |
| ANN-01 | Build annotation guide and pilot | DAT-02 | 100-record pilot and revised guide |
| ANN-02 | Complete double annotation | ANN-01 | Agreement and adjudication report |
| MOD-01 | Benchmark and select text models | ANN-02 | Model card and error analysis |
| ANA-01 | Build temporal and reaction aggregates | MOD-01 | Versioned aggregate tests |
| ANA-02 | Build hazard/DYFI/SVI spatial joins | SRC-01, MOD-01 | Join coverage and uncertainty report |
| ANA-03 | Produce IVI and sensitivity analysis | ANA-02 | Rank stability output |
| VIS-01 | Produce required charts | ANA-01, ANA-03 | Chart checklist and source links |
| WEB-01 | Build minimal read-only reviewer UI | VIS-01 | Frontend build and privacy test |
| REP-01 | Build report and reproduction package | VIS-01 | Clean reproduction run |
| DRV-01 | Upload staging package to Drive | REP-01 | File count/checksum verification |
| DRV-02 | Promote final manifest and permissions | DRV-01 | Read-back and access audit |

Parallel work is safe only where dependencies allow it. Source collectors may run in parallel after governance and credential checks; they must not edit shared schema files without coordination.

## 3. Implementation constraints

- Keep frontend and backend in separate top-level folders.
- Reuse standard library or existing project packages before adding dependencies.
- Add `.env.example`; never commit `.env`, tokens, keys, salts, cookies, raw data, or generated outputs.
- Every collector supports a dry run, explicit UTC bounds, pagination resume, rate-limit backoff, and manifest output.
- Paid collectors additionally support a cost estimate, per-run budget, global hard stop, and usage reconciliation.
- New non-trivial logic requires focused tests. Always run backend tests and frontend build/tests before handoff.
- Remove obsolete generated files; never delete user data or raw research inputs without explicit approval.
- Use official APIs and documented exports only.

## 4. Required environment values

See `.env.example`. An implementation agent must fail clearly when a required credential is missing and must not print secret values.

## 5. Stop conditions

Stop collection and report immediately if:

- X usage telemetry is unavailable or projected spend exceeds the per-run/global cap;
- API terms or permissions do not cover the intended research use;
- the event window, query version, or output location is ambiguous;
- pagination repeatedly returns inconsistent coverage;
- raw data would be uploaded to an incorrectly shared Drive folder;
- a deletion/compliance request cannot be honored from the stored schema;
- a source begins returning private or access-controlled content unexpectedly.

## 6. Definition of done

The project is complete only when collection coverage and cost are reconciled, cleaning attrition is auditable, model validation is documented, all charts reproduce from versioned aggregates, public outputs pass privacy review, Google Drive files read back with matching checksums, and the final manifest records the collection cutoff and known limitations.

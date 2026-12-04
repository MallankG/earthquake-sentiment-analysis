# Canonical Data Contract

The first collector release writes UTF-8 JSONL with schema version `0.1`. See the [collector guide](../backend/README.md) for the operational contract. The tables below describe the planned Parquet analytical layers.

## 1. Storage layers

| Layer | Purpose | Format | Mutability |
| --- | --- | --- | --- |
| `raw` | Exact approved API responses and request manifests | Compressed JSONL plus manifests | Immutable |
| `normalized` | Cross-platform records in the canonical schema | Parquet | Rebuildable |
| `analysis` | Labels, model outputs, joins, aggregates | Parquet | Versioned/rebuildable |
| `public` | De-identified aggregates and permitted examples | Parquet/CSV/PNG/PDF/Markdown | Versioned release |

Raw platform data and secrets must never be placed in Google Drive public/shared-by-link folders.

## 2. Core content record

| Field | Type | Rule |
| --- | --- | --- |
| `record_id` | string | Internal deterministic ID: source plus native ID |
| `source` | enum | `x`, `bluesky`, `reddit`, `youtube`, `mastodon`, `news`, `official` |
| `native_id` | string | Platform ID retained only where terms permit |
| `record_type` | enum | post, comment, reply, quote, repost, video, article, official_event |
| `parent_record_id` | nullable string | Crosswalked parent when available |
| `root_record_id` | nullable string | Conversation/thread root when available |
| `author_hash` | nullable string | HMAC of source and author ID using project salt |
| `created_at_utc` | timestamp | Required UTC event time |
| `created_at_original` | nullable string | Original timestamp/offset for audit |
| `collected_at_utc` | timestamp | Required snapshot time |
| `text_raw` | nullable string | Restricted exact platform text |
| `text_normalized` | nullable string | Unicode-normalized; URLs/usernames represented consistently |
| `language_source` | nullable string | Platform language value |
| `language_model` | nullable string | Detected BCP-47-like label plus confidence |
| `permalink` | nullable string | Stored only where permitted |
| `query_ids` | list<string> | Every query family that matched |
| `is_deleted` | boolean | Updated by compliance/deletion workflow |
| `schema_version` | string | Required |

## 3. Relevance and exclusion fields

| Field | Type | Meaning |
| --- | --- | --- |
| `relevance_label` | enum | relevant, irrelevant, ambiguous |
| `relevance_probability` | float | Calibrated probability when model-derived |
| `relevance_reason_codes` | list<enum> | earthquake_term, felt_report, event_link, location_match, authority_source, image_evidence, other |
| `storm_label` | enum | no_storm, mixed, storm_only, uncertain |
| `exclusion_reason` | nullable enum | storm_only, out_of_time, out_of_region, duplicate, inaccessible, policy, low_relevance, other |
| `filter_version` | string | Query/filter/model bundle version |

Filtering is non-destructive. Excluded records remain represented in restricted attrition tables so results can be audited without treating them as analysis observations.

## 4. Reactions snapshot

One row per `record_id`, reaction type, and observation time:

| Field | Type |
| --- | --- |
| `record_id` | string |
| `reaction_type` | enum: like, repost, quote, reply, comment, upvote_score, view, other |
| `reaction_count` | non-negative integer |
| `observed_at_utc` | timestamp |
| `source_field` | string |

Never compare raw reaction counts across platforms without platform normalization and age-at-observation controls.

## 5. Media record

| Field | Type | Rule |
| --- | --- | --- |
| `media_id` | string | Source-scoped ID |
| `record_id` | string | Parent content record |
| `media_type` | enum | image, video, gif, audio, link_preview |
| `source_url` | nullable string | Only if permitted |
| `local_restricted_path` | nullable string | Never in public output |
| `alt_text` | nullable string | Preserve when supplied |
| `width`, `height`, `duration_ms` | nullable integer | Native metadata |
| `sha256`, `phash` | nullable string | Exact and perceptual duplicate checks |
| `ocr_text` | nullable string | Optional restricted derivative |
| `media_model_version` | nullable string | Required for derived features |
| `license_or_policy_note` | nullable string | Access/retention basis |

## 6. Model output

Keep probabilities, not just hard labels.

- `sentiment_negative`, `sentiment_neutral`, `sentiment_positive`
- `emotion_fear`, `emotion_anxiety`, `emotion_anger`, `emotion_sadness`, `emotion_joy`, `emotion_relief`, `emotion_surprise`, `emotion_other`
- `information_type`: felt_report, damage_report, need_request, official_alert, news, rumor, correction, preparedness, humor, other
- `model_name`, `model_version`, `inference_at_utc`, `input_text_hash`

Labels that are not supported by the selected model remain null; do not fabricate probability distributions.

## 7. Location record

| Field | Type | Rule |
| --- | --- | --- |
| `record_id` | string | Parent record |
| `geometry_restricted` | nullable geometry | Exact source geometry, restricted |
| `analysis_geography_id` | nullable string | ZCTA/tract/county join key |
| `location_method` | enum | exact_geotag, place_polygon, explicit_text, source_location, none |
| `location_confidence` | enum | high, medium, low, none |
| `location_uncertainty_km` | nullable float | Estimated uncertainty |

Do not infer a person's home location from profile biographies. Place polygons may be aggregated, but their centroids are not exact user locations.

## 8. Hazard and vulnerability dimensions

- `earthquake_event`: USGS ID, magnitude/version, origin time, geometry, depth, review status.
- `hazard_by_geography`: event ID, geography ID, PGA, PGV, MMI, source product/version.
- `dyfi_by_geography`: event ID, geography ID, intensity, response count, source update time.
- `svi_by_geography`: SVI year, geography type, overall rank, theme ranks, selected indicators, comparison universe.
- `verified_impact`: source agency, time, geography, impact type, severity, source URL, verification status.

Use ZCTA rather than postal ZIP boundary terminology where the CDC dataset is ZCTA-based. Never compare SVI percentiles from different vintages as if they are a time series.

## 9. Quality checks

- Required IDs and timestamps are non-null and unique at their declared grain.
- `created_at_utc` is within the requested window, with documented late/edited exceptions.
- All probabilities are finite and in `[0, 1]`; each supported distribution sums to 1 within tolerance.
- Reaction counts are non-negative and snapshots do not move backward unless the source allows count revisions; revisions are flagged, not overwritten.
- Parent/root references either resolve or carry an external/missing reason.
- Exact duplicates share a cluster ID; deduplication never deletes raw rows.
- Every exclusion has a reason and filter version.
- Every aggregate records input dataset version, query coverage, and suppression rule.
- Public tables suppress cells with fewer than 10 distinct authors unless the data owner approves another threshold.

## 10. File and partition conventions

- Partition normalized content by `source` and UTC date.
- Use lowercase snake_case names and ISO 8601 UTC timestamps.
- Keep source-native payload fields in raw JSON; do not widen the canonical table for every source-only attribute.
- Every dataset directory includes `_manifest.json`, schema version, row count, time bounds, checksums, and build commit.

# Streamlit charts

Open a terminal in the project folder and run:

```sh
python3 -m pip install -r frontend/requirements.txt
python3 -m streamlit run frontend/streamlit_app.py
```

The dashboard has fourteen views when the selected snapshot has data for them:

1. Daily posts and replies by source.
2. Hourly post and reply counts around the mainshock.
3. Relevance decisions for posts and replies by source.
4. Positive, neutral and negative sentiment counts.
5. Daily sentiment counts by label.
6. USGS earthquake locations.
7. USGS magnitude by time, with the mainshock and nearby events grouped separately.
8. Scored versus unscored posts and replies by platform.
9. USGS “Did You Feel It?” intensity and report counts by ZIP code, on a map and by distance.
10. Emotions (fear, anger, sadness, joy), quake week against the day before and by day.
11. Sentiment in six-hour blocks after the mainshock.
12. Keyword topics and sentiment per topic.
13. Posts the relevance model sorted, by platform.
14. An "All stats" table with every source's counts, the baseline and collection status.

The coverage table and scored sample size accompany the charts. The map shows cataloged earthquakes. Response locations, ShakeMap and vulnerability correlations require additional data and are outside this dashboard.

Use the platform selector to filter daily response counts and relevance review. The hourly chart covers all included platforms and marks the 9:30 AM PST mainshock with a dashed line. Switch sentiment between counts and percentages. Percentages use the scored total for the corresponding day or overall chart. The magnitude filter updates both the map and timeline.

Every collection run refreshes `frontend/chart_data.json` from `data/latest/`, the newest results of every source, so a local `streamlit run` picks up new data on reload. The page shows when the snapshot was built. Run `python3 -m backend.publish` to refresh without collecting, or add `--publish` to the collect command to push the file to GitHub so the hosted app updates too. To build from a single run instead, run `python3 -m backend.chart_data data/runs/<run>`. Add `--labels path/to/reviewed.jsonl` to include entries with `record_id`, `human_relevance: "relevant"` and `human_sentiment` of `positive`, `neutral` or `negative`. The published snapshot contains aggregates and public USGS event information. Hand labels stay local. The collected records in `data/latest/` are in the private repository only; keep the repository private.

For preliminary sentiment on a new run:

```sh
python3 -m pip install -r backend/requirements-sentiment.txt
python3 -m backend.chart_data data/runs/<run> --model
```

The default model is [`cardiffnlp/twitter-xlm-roberta-base-sentiment`](https://huggingface.co/cardiffnlp/twitter-xlm-roberta-base-sentiment), trained on social-media posts in English, Spanish, Arabic, French, German, Hindi, Italian and Portuguese. It scores retained, non-duplicate posts, quote posts, replies and comments from Bluesky, Mastodon, Nextdoor, X and YouTube in those languages. The first run downloads about 1 GB. Pass another Hugging Face model name after `--model` to compare. Per-record labels and confidence go to `data/runs/<run>/sentiment.jsonl` so you can check them against the hand-labelled audit sample. Only aggregates go to the dashboard. For reviewed sentiment, use `--labels` in place of `--model`.

To host on [Streamlit Community Cloud](https://share.streamlit.io/), connect GitHub and choose `MallankG/earthquake-sentiment-analysis`, branch `main`, and main file `frontend/streamlit_app.py`. The repository is private, so the app defaults to private sharing.

The hosted app only changes when `frontend/chart_data.json` changes on `main`; `--publish` does that after each run. Check the hosted app's displayed cutoff and scored sample size before presenting.

For this private repository, authorize private-repo access in Streamlit's **Settings → Linked accounts → Source control**. Use the interactive picker to confirm Streamlit can see the repo, branch, and app file. [Streamlit GitHub setup](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account)

See the [paper comparison](../docs/DATA_SOURCES_AND_COSTS.md#comparison-with-casey-et-al) for the charts we adapted and the input data those charts use.

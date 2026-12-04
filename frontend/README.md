# Streamlit charts

Open a terminal in the project folder and run:

```sh
python3 -m pip install -r frontend/requirements.txt
python3 -m streamlit run frontend/streamlit_app.py
```

The dashboard has eight chart views when the selected snapshot has data for them:

1. Daily replies and comments by source.
2. Hourly response counts around the mainshock.
3. Response relevance decisions by source.
4. Positive, neutral and negative sentiment counts.
5. Daily sentiment counts by label.
6. USGS earthquake locations.
7. USGS magnitude by time, with the mainshock and nearby events grouped separately.
8. Scored versus unscored response candidates by platform.

The coverage table and scored sample size accompany the charts. The map shows cataloged earthquakes. Response locations, ShakeMap and vulnerability correlations require additional data and are outside this dashboard.

Use the platform selector to filter daily response counts and relevance review. The hourly chart covers all included platforms and marks the 9:30 AM PST mainshock with a dashed line. Switch sentiment between counts and percentages. Percentages use the scored total for the corresponding day or overall chart. The magnitude filter updates both the map and timeline.

To refresh, run `python3 -m backend.chart_data data/runs/<run>`. Add `--labels path/to/reviewed.jsonl` to include entries with `record_id`, `human_relevance: "relevant"` and `human_sentiment` of `positive`, `neutral` or `negative`. The published snapshot contains aggregates and public USGS event information. Keep individual labels and responses local.

For preliminary sentiment on a new run:

```sh
python3 -m pip install -r backend/requirements-sentiment.txt
python3 -m backend.chart_data data/runs/<run> --vader
```

VADER scores English replies and comments from eligible sources that passed the earthquake relevance rules. The dashboard marks these results as preliminary and shows the scored sample size. For reviewed sentiment, use `--labels` in place of `--vader`.

To host on [Streamlit Community Cloud](https://share.streamlit.io/), connect GitHub and choose `MallankG/earthquake-sentiment-analysis`, branch `main`, and main file `frontend/streamlit_app.py`. The repository is private, so the app defaults to private sharing.

After testing a refresh locally, push the dashboard update and its aggregate `frontend/chart_data.json` to the deployment branch. Check the hosted app's displayed cutoff and scored sample size before presenting.

For this private repository, authorize private-repo access in Streamlit's **Settings → Linked accounts → Source control**. Use the interactive picker to confirm Streamlit can see the repo, branch, and app file. [Streamlit GitHub setup](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account)

See the [paper comparison](../docs/DATA_SOURCES_AND_COSTS.md#comparison-with-casey-et-al) for the charts we adapted and the input data those charts use.

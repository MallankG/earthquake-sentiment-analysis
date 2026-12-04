# Streamlit charts

Open a terminal in the project folder and run:

```sh
python3 -m pip install -r frontend/requirements.txt
python3 -m streamlit run frontend/streamlit_app.py
```

The dashboard shows daily response counts, hourly activity near the mainshock, relevance review, sentiment totals and trends when reviewed labels exist, and official USGS event locations and magnitudes. The map shows earthquakes only. This collection lacks verified locations for public responses.

To refresh, run `python3 -m backend.chart_data data/runs/<run>`. Add `--labels path/to/reviewed.jsonl` to include entries with `record_id`, `human_relevance: "relevant"` and `human_sentiment` of `positive`, `neutral` or `negative`. The published snapshot contains aggregates and public USGS event information. Keep individual labels and responses local.

To host on [Streamlit Community Cloud](https://share.streamlit.io/), connect GitHub and choose `MallankG/earthquake-sentiment-analysis`, branch `main`, and main file `frontend/streamlit_app.py`. The repository is private, so the app defaults to private sharing.

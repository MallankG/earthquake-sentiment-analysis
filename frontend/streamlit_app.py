"""Charts for public reactions to the November 28 Los Angeles earthquake."""

import json
from pathlib import Path

import altair as alt
import streamlit as st

st.set_page_config(page_title="LA earthquake responses", layout="wide")
st.title("LA earthquake responses")
st.markdown("November 28, 2026 · M5.0 near Manhattan Beach")
data = json.loads(Path(__file__).with_name("chart_data.json").read_text(encoding="utf-8"))
st.caption(f"Collection cutoff {data['window']['end_exclusive'][:19].replace('T', ' ')} UTC")

activity, sentiment, earthquake = st.tabs(["Public responses", "Sentiment", "Earthquake context"])


def plot(rows, x, y, *, color=None, line=False):
    chart = alt.Chart(alt.Data(values=rows))
    chart = chart.mark_line(point=True) if line else chart.mark_bar()
    encoding = {"x": x, "y": y, "tooltip": [
        alt.Tooltip(f"{key}:{'Q' if isinstance(value, int) else 'N'}", title=key.replace("_", " ").title())
        for key, value in rows[0].items()
    ]}
    if color:
        encoding["color"] = color
    st.altair_chart(chart.encode(**encoding), width="stretch")


with activity:
    st.header("Replies and comments by day")
    st.caption("Includes responses awaiting relevance review. Collection limits affect the counts.")
    if data["daily"]:
        plot(data["daily"], alt.X("day:O", title="Pacific date"), alt.Y("responses:Q", title="Responses"),
             color=alt.Color("source:N", title="Source"))
    else:
        st.info("This snapshot has no response candidates.")
    st.subheader("Activity around the mainshock")
    if data["hourly"]:
        plot(data["hourly"], alt.X("hour:O", title="Pacific hour"), alt.Y("responses:Q", title="Responses"))
        st.caption("The mainshock occurred at 9:30 AM PST. Only hours with collected responses are shown.")
    st.subheader("Relevance review by source")
    if data["review"]:
        plot(data["review"], alt.X("source:N", title="Source"), alt.Y("responses:Q", title="Responses"),
             color=alt.Color("decision:N", title="Review status"))
    with st.expander("Collection coverage"):
        st.dataframe(data["coverage"], hide_index=True)

with sentiment:
    st.header("Sentiment in earthquake responses")
    if data["sentiment"]:
        method = data.get("sentiment_method", "Reviewed labels")
        n = data.get("sentiment_n", sum(row["responses"] for row in data["sentiment"]))
        st.caption(f"{method} · {n} scored responses")
        if method.startswith("VADER"):
            st.info("Preliminary automated scores for English responses that passed relevance rules. The sample is small and has not been validated against human labels.")
        plot(data["sentiment"], alt.X("label:N", title="Sentiment"), alt.Y("responses:Q", title="Scored responses"))
        st.subheader("Sentiment over time")
        plot(data["sentiment_daily"], alt.X("day:O", title="Pacific date"),
             alt.Y("responses:Q", title="Scored responses"), color=alt.Color("label:N", title="Sentiment"))
    else:
        st.info("Sentiment charts appear when reviewed labels are included in the next snapshot.")
    if data.get("scoring_coverage"):
        st.subheader("Which responses were scored?")
        plot(data["scoring_coverage"], alt.X("source:N", title="Source"),
             alt.Y("responses:Q", title="Response candidates"), color=alt.Color("status:N", title="Scoring status"))

with earthquake:
    st.header("USGS earthquake locations")
    if data["events"]:
        st.map(data["events"], latitude="latitude", longitude="longitude", zoom=8)
        st.subheader("Recorded earthquake magnitudes")
        chart = alt.Chart(alt.Data(values=data["events"])).mark_circle(size=65).encode(
            x=alt.X("time:T", title="Time (UTC)", scale=alt.Scale(type="utc")),
            y=alt.Y("magnitude:Q", title="Magnitude"),
            color=alt.Color("event:N", title="Catalog grouping"),
            tooltip=["time:T", "magnitude:Q", "event:N"],
        )
        st.altair_chart(chart, width="stretch")
    else:
        st.info("No USGS events appear in this snapshot.")

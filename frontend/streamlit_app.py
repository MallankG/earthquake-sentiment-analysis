"""Interactive charts for the November 28 Los Angeles earthquake."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import streamlit as st

PACIFIC = ZoneInfo("America/Los_Angeles")
SENTIMENT = ["negative", "neutral", "positive"]
SENTIMENT_COLORS = ["#b34334", "#62717f", "#14756b"]
EMOTIONS = ["fear", "anger", "sadness", "joy"]
EMOTION_COLORS = ["#6a3d9a", "#b34334", "#215a80", "#d49a1f"]
BLUE = "#215a80"
PLATFORMS = {"bluesky": "Bluesky", "youtube": "YouTube", "x": "X", "usgs": "USGS",
             "gdelt": "GDELT", "news_seed": "Curated news", "rss": "News feeds", "mastodon": "Mastodon", "nextdoor": "Nextdoor",
             "google_news": "Google News", "firecrawl": "Firecrawl news"}

st.set_page_config(page_title="LA earthquake responses", layout="wide")
st.html("""
<style>
  [data-testid="stMainBlockContainer"] {
    max-width: 62rem;
    padding: 2.5rem clamp(1rem, 4vw, 3rem) 3rem;
  }
  .report-title {
    border-top: 3px solid #215a80;
    padding-top: 1rem;
    margin-bottom: .75rem;
    animation: report-in .25s ease-out;
  }
  .report-title h1 { padding: 0; font-size: clamp(2rem, 5vw, 3.25rem); letter-spacing: -.045em; }
  .report-title p { margin: .55rem 0 0; color: inherit; opacity: .76; font-size: .9rem; }
  [data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
  [data-testid="stTabs"] [role="tab"] { min-height: 2.75rem; }
  @keyframes report-in { from { opacity: .5; transform: translateY(4px); } }
  @media (max-width: 520px) {
    [data-testid="stMainBlockContainer"] { padding-top: 1.5rem; }
    .st-key-report_metrics [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-report_metrics [data-testid="stColumn"] { flex: 1 1 5.5rem; min-width: 0; }
  }
  @media (prefers-reduced-motion: reduce) { .report-title { animation: none; } }
</style>
""")

data = json.loads(Path(__file__).with_name("chart_data.json").read_text(encoding="utf-8"))


def pacific(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(PACIFIC)


def platform(source):
    return PLATFORMS.get(source, source.replace("_", " ").title())


def series(rows):
    return [{**r, "platform": platform(r["source"])} for r in rows]


def period_shares(rows, group):
    totals = Counter()
    for row in rows:
        totals[row.get(group)] += row["responses"]
    return [{**row, "share": row["responses"] / totals[row.get(group)]} for row in rows]


def chart_view(chart, height=250):
    chart = (chart.properties(height=height)
             .configure_axis(gridColor="#dfe6eb", domain=False, tickSize=0, labelPadding=8,
                             labelFontSize=11, titleFontSize=12, titlePadding=12)
             .configure_legend(orient="top", columns=3, labelFontSize=11, titleFontSize=11)
             .configure_view(stroke=None))
    st.altair_chart(chart, width="stretch")


def bars(rows, x, y, tooltip, color=None, height=250, size=None):
    if not rows:
        st.info("No records match this view.")
        return
    style = {"size": size} if size else {}
    chart = alt.Chart(alt.Data(values=rows)).mark_bar(color=BLUE, cornerRadiusEnd=2, **style).encode(
        x=x, y=y, tooltip=tooltip,
    )
    if color is not None:
        chart = chart.encode(color=color)
    chart_view(chart, height)


def sentiment_color():
    return alt.Color("label:N", title="Sentiment", scale=alt.Scale(domain=SENTIMENT, range=SENTIMENT_COLORS))


def versus_baseline(group, daily):
    """Each day's sentiment shares next to the day before the earthquake."""
    before = [{"period": "Day before", "label": r["label"], "responses": r["responses"]}
              for r in data.get("baseline", {}).get("sentiment", []) if r["group"] == group]
    after = [{"period": datetime.fromisoformat(r["day"]).strftime("%b %d"), "label": r["label"],
              "responses": r["responses"]} for r in daily]
    rows = period_shares(before + after, "period")
    order = list(dict.fromkeys(r["period"] for r in rows))
    bars(rows, alt.X("share:Q", title="Share of scored items", axis=alt.Axis(format=".0%")),
         alt.Y("period:N", sort=order, title=None),
         ["period:N", "label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")],
         sentiment_color(), height=40 + 26 * len(order))
    if not before:
        st.caption("No baseline scores yet. Run python -m backend.baseline, then refresh.")


def day_axis():
    return alt.X("day:T", title="Pacific date", scale=alt.Scale(type="utc", padding=18),
                 axis=alt.Axis(format="%b %d", labelOverlap="greedy", tickCount=6))


cutoff = pacific(data["window"]["end_exclusive"]).strftime("%b %d, %Y · %H:%M %Z")
st.html(f'<header class="report-title"><h1>LA earthquake responses</h1>'
        f'<p>M5.0 near Manhattan Beach · November 28, 2026 · Data through {cutoff}</p></header>')
if data.get("generated_at"):
    st.caption(f"Refreshed {pacific(data['generated_at']).strftime('%b %d, %Y · %H:%M %Z')}. "
               "Reload the page after a collection run to see new data.")
with st.container(key="report_metrics"):
    posts, replies, scored, events = st.columns(4)
    posts.metric("Posts", sum(r["responses"] for r in data["daily"] if r.get("kind", "reply") == "post"),
                 help="Original posts, quote posts and YouTube videos, excluding duplicates and off-topic items.")
    replies.metric("Replies", sum(r["responses"] for r in data["daily"] if r.get("kind", "reply") == "reply"),
                   help="Replies and comments, excluding duplicates and off-topic items.")
    scored.metric("Scored", sum(r["responses"] for r in data["sentiment"]), help="Posts and replies with a sentiment label.")
    events.metric("USGS events", len(data["events"]))

activity, sentiment, deeper, earthquake, stats = st.tabs(
    ["Responses", "Sentiment", "Emotions and topics", "USGS events", "All stats"])

with activity:
    source_ids = sorted({r["source"] for r in data["review"]} | {r["source"] for r in data["daily"]})
    selected = st.selectbox("Platform for daily counts and review", [None, *source_ids],
                            format_func=lambda value: platform(value) if value else "All platforms", width=360)

    st.subheader("Daily posts and replies")
    daily = series(r for r in data["daily"] if selected is None or r["source"] == selected)
    bars(daily, day_axis(), alt.Y("responses:Q", title="Posts and replies", axis=alt.Axis(tickMinStep=1)),
         [alt.Tooltip("day:N", title="Pacific date"), "platform:N", alt.Tooltip("kind:N", title="Type"), "responses:Q"],
         alt.Color("platform:N", title="Platform"), height=255, size=17)
    st.caption("Counts include candidates awaiting relevance review.")

    st.subheader("Hours around the mainshock")
    if data["hourly"]:
        hourly = [{**r, "hour": pacific(r["hour"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "pacific_hour": pacific(r["hour"]).strftime("%b %d, %H:%M %Z")} for r in data["hourly"]]
        clock = alt.X("hour:T", title="Pacific time", scale=alt.Scale(type="utc"),
                      axis=alt.Axis(format="%b %d %H:%M", tickCount=5, labelOverlap="greedy"))
        activity_bars = alt.Chart(alt.Data(values=hourly)).mark_bar(color=BLUE, size=14).encode(
            x=clock, y=alt.Y("responses:Q", title="Posts and replies", axis=alt.Axis(tickMinStep=1)),
            tooltip=[alt.Tooltip("pacific_hour:N", title="Pacific hour"), "responses:Q"],
        )
        mainshock = {"hour": "2026-11-28T09:30:29Z", "event": "Mainshock · Nov 28, 09:30 PST"}
        event_mark = alt.Chart(alt.Data(values=[mainshock])).mark_rule(
            color="#b34334", strokeDash=[5, 4], size=2
        ).encode(x=clock, tooltip=["event:N"])
        chart_view(activity_bars + event_mark, 220)
        st.caption("All platforms. The dashed line marks the mainshock at 9:30 AM PST.")
    else:
        st.info("No hourly responses are available around the mainshock.")

    st.subheader("Relevance review")
    review = series(r for r in data["review"] if selected is None or r["source"] == selected)
    bars(review, alt.X("responses:Q", title="Posts and replies"), alt.Y("platform:N", title=None),
         ["platform:N", "decision:N", "responses:Q"],
         alt.Color("decision:N", title="Review status", scale=alt.Scale(
             domain=["retain", "review", "exclude"], range=["#14756b", "#b47521", "#687584"])),
         height=max(105, min(240, len(source_ids) * 29 + 40)))
    with st.expander("Collection coverage by source"):
        st.dataframe([{"Source": platform(r["source"]), "Status": r["status"].title()}
                      for r in data["coverage"]], hide_index=True)

with sentiment:
    if data["sentiment"]:
        method = data.get("sentiment_method", "Reviewed labels")
        count = sum(r["responses"] for r in data["sentiment"])
        st.caption(f"{method} · {count:,} scored posts and replies")
        if method.startswith("Model"):
            st.caption("Automated scores for retained posts and replies in English, Spanish and six other supported "
                       "languages. Check them against hand-labelled samples before drawing conclusions.")
        display = st.segmented_control("Display sentiment as", ["Counts", "Percent"], default="Counts") or "Counts"
        percent = display == "Percent"
        measure = "share:Q" if percent else "responses:Q"
        label = "Share of scored responses" if percent else "Scored responses"
        axis = alt.Axis(format=".0%") if percent else alt.Axis(tickMinStep=1)
        totals = period_shares(data["sentiment"], "overall")
        st.subheader("Sentiment breakdown")
        bars(totals, alt.X(measure, title=label, axis=axis), alt.Y("label:N", sort=SENTIMENT, title=None),
             ["label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")], sentiment_color(), height=160)
        st.subheader("Sentiment by day")
        bars(period_shares(data["sentiment_daily"], "day"), day_axis(), alt.Y(measure, title=label, axis=axis),
             [alt.Tooltip("day:N", title="Pacific date"), "label:N", "responses:Q",
              alt.Tooltip("share:Q", format=".0%")], sentiment_color(), size=17)
        if percent:
            st.caption("Each day uses its own scored total. Hover over a bar to see the count.")
        st.subheader("Compared with the day before")
        versus_baseline("social", data["sentiment_daily"])
        st.caption("The day before (Nov 27, 9 AM to Nov 28, 9 AM PST) uses general Los Angeles posts, since "
                   "almost nobody posts about an earthquake before it happens.")
    else:
        st.info("No sentiment scores are available for this snapshot.")
    if data.get("news_sentiment"):
        st.subheader("News headline sentiment")
        news_total = sum(r["responses"] for r in data["news_sentiment"])
        st.caption(f"{news_total:,} scored headlines from GDELT, Google News and publisher feeds. The model was "
                   "trained on social posts, so treat headline scores as a rough signal.")
        bars(period_shares(data["news_sentiment"], "overall"),
             alt.X("share:Q", title="Share of scored headlines", axis=alt.Axis(format=".0%")),
             alt.Y("label:N", sort=SENTIMENT, title=None),
             ["label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")], sentiment_color(), height=160)
        versus_baseline("news", data.get("news_sentiment_daily", []))
    if data.get("scoring_coverage"):
        st.subheader("Scored and unscored responses")
        bars(series(data["scoring_coverage"]), alt.X("responses:Q", title="Response candidates"),
             alt.Y("platform:N", title=None), ["platform:N", "status:N", "responses:Q"],
             alt.Color("status:N", title="Scoring status", scale=alt.Scale(
                 domain=["Scored", "Unscored"], range=[BLUE, "#80909f"])), height=125)

analysis = data.get("analysis", {})


def emotion_color():
    return alt.Color("label:N", title="Emotion", scale=alt.Scale(domain=EMOTIONS, range=EMOTION_COLORS))


with deeper:
    if not analysis:
        st.info("Run python -m backend.publish to add emotions, topics and model relevance.")
    if analysis.get("emotion"):
        st.subheader("Emotions")
        st.caption(f"{sum(r['responses'] for r in analysis['emotion']):,} retained posts and replies scored with "
                   "MilaNLProc/xlm-emo-t (anger, fear, joy, sadness). Like sentiment, these are model scores.")
        before = [{"period": "Day before", **r} for r in data.get("baseline", {}).get("emotion", [])]
        after = [{"period": "Quake week", **r} for r in analysis["emotion"]]
        bars(period_shares(before + after, "period"), alt.X("share:Q", title="Share of scored posts",
             axis=alt.Axis(format=".0%")), alt.Y("period:N", sort=["Day before", "Quake week"], title=None),
             ["period:N", "label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")], emotion_color(), height=110)
        st.subheader("Emotions by day")
        bars(period_shares(analysis["emotion_daily"], "day"), day_axis(),
             alt.Y("share:Q", title="Share of scored posts", axis=alt.Axis(format=".0%")),
             [alt.Tooltip("day:N", title="Pacific date"), "label:N", "responses:Q",
              alt.Tooltip("share:Q", format=".0%")], emotion_color(), size=17)
    if analysis.get("sentiment_hours"):
        st.subheader("How sentiment changed after the shock")
        st.caption("Scored posts and replies in six-hour blocks after the mainshock (9:30 AM PST, Nov 28).")
        rows = period_shares(analysis["sentiment_hours"], "hours")
        chart = alt.Chart(alt.Data(values=rows)).mark_area().encode(
            x=alt.X("hours:Q", title="Hours since the mainshock", axis=alt.Axis(tickMinStep=12)),
            y=alt.Y("share:Q", title="Share of scored posts", axis=alt.Axis(format=".0%"), stack="normalize"),
            color=sentiment_color(), order=alt.Order("label:N", sort="ascending"),
            tooltip=["hours:Q", "label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")])
        chart_view(chart)
        totals = Counter()
        for r in analysis["sentiment_hours"]:
            totals[r["hours"]] += r["responses"]
        bars([{"hours": h, "responses": n} for h, n in sorted(totals.items())],
             alt.X("hours:O", title="Hours since the mainshock (start of each six-hour block)"),
             alt.Y("responses:Q", title="Scored posts"), ["hours:O", "responses:Q"], height=160)
    if analysis.get("topics"):
        st.subheader("Topics")
        st.caption("Keyword topics in English and Spanish. A post can mention several topics.")
        bars(analysis["topics"], alt.X("responses:Q", title="Retained posts and replies"),
             alt.Y("topic:N", sort="-x", title=None), ["topic:N", "responses:Q"], height=40 + 24 * len(analysis["topics"]))
        st.subheader("Sentiment by topic")
        rows = period_shares(analysis["topic_sentiment"], "topic")
        bars(rows, alt.X("share:Q", title="Share of scored posts", axis=alt.Axis(format=".0%")),
             alt.Y("topic:N", sort=[r["topic"] for r in analysis["topics"]], title=None),
             ["topic:N", "label:N", "responses:Q", alt.Tooltip("share:Q", format=".0%")], sentiment_color(),
             height=40 + 24 * len(analysis["topics"]))
    if analysis.get("relevance_sorted"):
        st.subheader("Posts sorted by the relevance model")
        sorted_total = sum(r["responses"] for r in analysis["relevance_sorted"])
        st.caption(f"{sorted_total:,} posts the keyword rules could not decide were sorted by a zero-shot model "
                   "(mDeBERTa XNLI): about the California earthquake, another earthquake, or unrelated. "
                   "Relevant posts are now counted and scored.")
        bars(series(analysis["relevance_sorted"]), alt.X("responses:Q", title="Posts and replies"),
             alt.Y("platform:N", title=None), ["platform:N", "verdict:N", "responses:Q"],
             alt.Color("verdict:N", title="Model verdict", scale=alt.Scale(
                 domain=["relevant", "not relevant"], range=[BLUE, "#80909f"])), height=125)

with earthquake:
    st.subheader("Earthquake locations")
    if data["events"]:
        options = ["All magnitudes", "M3.5+", "M4.5+"]
        selected = st.selectbox("Magnitude filter", options, width=260)
        threshold = dict(zip(options, (0, 3.5, 4.5)))[selected]
        shown = [{**r, "event": r["event"].replace("_", " ").capitalize(),
                  "pacific_time": pacific(r["time"]).strftime("%b %d, %H:%M %Z")}
                 for r in data["events"] if r["magnitude"] >= threshold]
        st.caption(f"{len(shown)} of {len(data['events'])} cataloged events. The map uses USGS epicenters.")
        if shown:
            st.map(shown, latitude="latitude", longitude="longitude", zoom=8, height=310)
            st.subheader("Magnitude timeline")
            chart = alt.Chart(alt.Data(values=shown)).mark_circle(size=85, opacity=.85).encode(
                x=alt.X("time:T", title="Time (UTC)", scale=alt.Scale(type="utc"),
                        axis=alt.Axis(tickCount=5, labelOverlap="greedy")),
                y=alt.Y("magnitude:Q", title="Magnitude", scale=alt.Scale(zero=False)),
                color=alt.Color("event:N", title="Catalog grouping"),
                tooltip=[alt.Tooltip("pacific_time:N", title="Pacific time"), "magnitude:Q", "event:N"],
            )
            chart_view(chart)
            with st.expander("View event data"):
                st.dataframe(shown, hide_index=True)
        else:
            st.info("No events meet the selected magnitude.")
    else:
        st.info("No USGS events appear in this snapshot.")

    st.subheader("Felt reports by ZIP code")
    felt = data.get("felt_zip", [])
    if felt:
        minimum = st.slider("Minimum reports per ZIP", 1, 20, 1)
        shown = [r for r in felt if r["responses"] >= minimum]
        st.caption(f"{sum(r['responses'] for r in shown):,} USGS “Did You Feel It?” reports across "
                   f"{len(shown)} ZIP codes. Color is community intensity (CDI); size is the report count.")
        chart = alt.Chart(alt.Data(values=[r for r in shown if r["latitude"] is not None])).mark_circle(opacity=.8, stroke="white", strokeWidth=.5).encode(
            longitude="longitude:Q", latitude="latitude:Q",
            size=alt.Size("responses:Q", title="Reports", scale=alt.Scale(type="sqrt", range=[12, 600])),
            color=alt.Color("cdi:Q", title="Intensity (CDI)", scale=alt.Scale(scheme="orangered", domain=[1, 8])),
            tooltip=[alt.Tooltip("zip:N", title="ZIP"), alt.Tooltip("cdi:Q", title="Intensity"),
                     alt.Tooltip("responses:Q", title="Reports"), alt.Tooltip("distance_km:Q", title="Distance (km)")],
        ).project(type="mercator")
        chart_view(chart, 380)
        st.subheader("Intensity by distance")
        chart_view(alt.Chart(alt.Data(values=shown)).mark_circle(opacity=.7, color=BLUE).encode(
            x=alt.X("distance_km:Q", title="Distance from epicenter (km)", scale=alt.Scale(type="symlog")),
            y=alt.Y("cdi:Q", title="Intensity (CDI)"),
            size=alt.Size("responses:Q", title="Reports", scale=alt.Scale(type="sqrt", range=[12, 400])),
            tooltip=[alt.Tooltip("zip:N", title="ZIP"), "cdi:Q", "responses:Q", "distance_km:Q"]), 240)
        with st.expander("View ZIP data"):
            st.dataframe(shown, hide_index=True)
    else:
        st.info("No USGS felt-report ZIP data is in this snapshot.")

with stats:
    st.subheader("Every source")
    st.caption("Collected is every record saved. Retain, review and exclude are relevance decisions after duplicates "
               "are removed. Sentiment columns count scored items.")
    if analysis.get("source_stats"):
        table = [{"Source": platform(r["source"]), "Collected": r["collected"], "Duplicates": r["duplicates"],
                  "Posts": r["posts"], "Replies": r["replies"], "Other": r["other"], "Retained": r["retain"],
                  "Review": r["review"], "Excluded": r["exclude"], "Scored": r["scored"],
                  "Negative": r["negative"], "Neutral": r["neutral"], "Positive": r["positive"],
                  "Negative %": f"{r['negative'] / r['scored']:.0%}" if r["scored"] else ""}
                 for r in analysis["source_stats"]]
        total = {k: sum(row[k] for row in table) for k in table[0] if k not in ("Source", "Negative %")}
        total |= {"Source": "Total", "Negative %": f"{total['Negative'] / total['Scored']:.0%}" if total["Scored"] else ""}
        st.dataframe(table + [total], hide_index=True)
    base = data.get("baseline", {})
    if base:
        st.subheader("Day before (baseline)")
        st.dataframe([{"Group": r["group"], "Records": r["records"]} for r in base.get("counts", [])], hide_index=True)
        st.dataframe([{"Group": r["group"], "Sentiment": r["label"], "Scored": r["responses"]}
                      for r in base.get("sentiment", [])], hide_index=True)
    st.subheader("Collection status")
    st.dataframe([{"Source": platform(r["source"]), "Status": r["status"]} for r in data["coverage"]], hide_index=True)

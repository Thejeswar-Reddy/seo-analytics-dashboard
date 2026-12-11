"""app.py - Streamlit dashboard.  Run with:  streamlit run app.py

Flow: import CSV -> clean (data_processor) -> store in SQLite (database)
      -> SQL reports + insights (analytics) -> charts and downloads (this file).
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics as an
import database as db
from data_processor import DataValidationError, load_csv, clean_dataframe

SAMPLE_CSV = Path(__file__).parent / "sample_data" / "sample_search_console_data.csv"

st.set_page_config(page_title="SEO Analytics Dashboard", page_icon="📈", layout="wide")
st.markdown("""<style>
.block-container{padding-top:2rem;max-width:1300px}
[data-testid="stMetric"]{background:#f6f8fa;border:1px solid #dde3ea;border-radius:8px;padding:.8rem 1rem}
</style>""", unsafe_allow_html=True)

conn = db.connect()


# ---------------- helpers ----------------
def short(url):
    """Remove the domain so page names fit in charts and tables ('https://a.com/blog/x' -> '/blog/x')."""
    if "://" not in url:
        return url
    rest = url.split("://", 1)[1]
    return "/" + rest.split("/", 1)[1] if "/" in rest else "/"


def pct(x):
    return f"{x:.2%}"


def table(df, rename):
    """Show a DataFrame with friendly column names and rounded numbers."""
    out = df.copy()
    for col in ("ctr", "clicks_change_pct"):
        if col in out:
            out[col] = (out[col] * 100).round(2)
    for col in ("position", "position_before", "position_after", "position_change"):
        if col in out:
            out[col] = out[col].round(1)
    st.dataframe(out.rename(columns=rename), hide_index=True)


def import_dataframe(name, source, clean, report):
    ds_id = db.create_dataset(conn, name, source)
    inserted, updated = db.insert_rows(conn, ds_id, clean)
    st.session_state["last_import"] = {"name": name, "inserted": inserted, "updated": updated, "report": report}
    st.session_state["selected_dataset"] = ds_id


# ---------------- sidebar: data ----------------
st.sidebar.title("📈 SEO Analytics")
st.sidebar.header("1. Add data")

with st.sidebar.expander("Upload Search Console CSV", expanded=True):
    upload = st.file_uploader("CSV file", type=["csv"], help="Needs Date, Clicks, Impressions and a Query and/or Page column.")
    default_name = Path(upload.name).stem if upload else ""
    name = st.text_input("Dataset name", value=default_name, help="Importing the same name again updates rows instead of duplicating them.")
    if st.button("Import my data", disabled=upload is None):
        try:
            clean, report = clean_dataframe(load_csv(upload))
            import_dataframe(name, "gsc", clean, report)
        except (DataValidationError, ValueError) as exc:
            st.error(str(exc))

with st.sidebar.expander("Or try the demo"):
    st.caption("Loads **fictional** sample data so you can explore the dashboard. It is not real Search Console data.")
    if st.button("Load SAMPLE demo data"):
        clean, report = clean_dataframe(load_csv(SAMPLE_CSV))
        import_dataframe(db.SAMPLE_DATASET_NAME, "sample", clean, report)

datasets = db.list_datasets(conn)
st.sidebar.header("2. Choose dataset")
if datasets.empty:
    st.title("SEO Analytics and Search Performance Dashboard")
    st.info("No data yet. Upload a Google Search Console CSV in the sidebar, or load the sample demo data.")
    st.markdown("""**Expected CSV columns:** `Date, Query, Page, Clicks, Impressions` (optional: `CTR, Position`).
Search Console's own *Performance* export is split by dimension and has no Date + Query + Page rows together;
see the README for how to obtain a file in this format.""")
    st.stop()

labels = {int(r.id): f"{'[SAMPLE] ' if r.source == 'sample' else '[YOUR DATA] '}{r['name']}" for _, r in datasets.iterrows()}
ids = list(labels)
if st.session_state.get("selected_dataset") not in ids:
    st.session_state["selected_dataset"] = ids[0]
dataset_id = st.sidebar.selectbox("Dataset", ids, format_func=labels.get, key="selected_dataset")
meta = datasets[datasets["id"] == dataset_id].iloc[0]
is_sample = meta["source"] == "sample"

if st.sidebar.button("Delete this dataset"):
    db.delete_dataset(conn, dataset_id)
    st.rerun()

# ---------------- sidebar: filters ----------------
st.sidebar.header("3. Filters")
lo, hi = pd.to_datetime(meta["first_date"]).date(), pd.to_datetime(meta["last_date"]).date()
picked = st.sidebar.date_input("Date range", value=(lo, hi), min_value=lo, max_value=hi)
if not isinstance(picked, (tuple, list)) or len(picked) != 2:
    st.info("Pick both a start and an end date in the sidebar.")
    st.stop()
pages = st.sidebar.multiselect("Pages (empty = all)", db.list_pages(conn, dataset_id), format_func=short)
query_text = st.sidebar.text_input("Query contains", help="Case-insensitive text match, e.g. 'seo'.")
f = an.Filters(dataset_id, picked[0].isoformat(), picked[1].isoformat(), tuple(pages), query_text)

# ---------------- header ----------------
st.title("SEO Analytics and Search Performance Dashboard")
if is_sample:
    st.warning("**SAMPLE DATA.** You are viewing a fictional demo dataset generated by a script. "
               "These numbers are not real Search Console results.")
else:
    st.success(f"Showing your uploaded CSV: **{meta['name']}** ({meta['row_count']:,} rows, imported {meta['imported_at']}). "
               "The app cannot verify that the file really came from Search Console.")

if "last_import" in st.session_state:
    li, r = st.session_state["last_import"], st.session_state["last_import"]["report"]
    with st.expander(f"Data quality report for the last import: {li['name']}"):
        st.write(f"**{r['rows_in']:,}** rows read, **{r['rows_out']:,}** kept. Stored: {li['inserted']:,} new, {li['updated']:,} updated (no duplicates created).")
        st.table(pd.DataFrame({"Check": ["Duplicate rows merged", "Rows dropped: invalid date", "Rows dropped: invalid or negative numbers",
                                         "Rows dropped: clicks > impressions", "Empty query/page replaced by '(not provided)'",
                                         "Rows without position", "CTR column disagrees with clicks/impressions"],
                               "Rows": [r["duplicates_merged"], r["dropped_invalid_date"], r["dropped_invalid_numbers"],
                                        r["dropped_clicks_exceed_impressions"], r["missing_query_or_page_filled"],
                                        r["missing_position"], r["ctr_mismatches"]]}).set_index("Check"))

k = an.kpis(conn, f)
if k["impressions"] == 0:
    st.warning("No data matches these filters. Widen the date range or clear the page/query filters.")
    st.stop()
prev_f = an.previous_period(conn, f)
pk = an.kpis(conn, prev_f) if prev_f else None
has_prev = bool(pk and pk["impressions"])

tab_over, tab_q, tab_p, tab_ins, tab_exp = st.tabs(["Overview", "Queries", "Pages", "Insights", "Export"])

# ---------------- overview ----------------
with tab_over:
    c1, c2, c3, c4 = st.columns(4)
    d = lambda cur, prev: f"{(cur - prev) / prev:+.1%}" if has_prev and prev else None
    c1.metric("Clicks", f"{k['clicks']:,}", d(k["clicks"], pk["clicks"] if pk else 0),
              help="How many times people clicked your result in Google search.")
    c2.metric("Impressions", f"{k['impressions']:,}", d(k["impressions"], pk["impressions"] if pk else 0),
              help="How many times your result was shown in search results.")
    c3.metric("CTR", pct(k["ctr"]), f"{(k['ctr'] - pk['ctr']) * 100:+.2f} pp" if has_prev else None,
              help="Click-through rate = clicks ÷ impressions (total clicks over total impressions, not an average of row CTRs).")
    pos_delta = f"{k['position'] - pk['position']:+.1f}" if has_prev and k["position"] is not None and pk["position"] is not None else None
    c4.metric("Avg. position", f"{k['position']:.1f}" if k["position"] is not None else "n/a", pos_delta, delta_color="inverse",
              help="Average ranking in results (1 = top). Weighted by impressions. Lower is better, so a falling number is shown as good.")
    st.caption("Arrows compare with the previous period of the same length" + (f" ({prev_f.start} to {prev_f.end})." if has_prev else ": not available (no earlier data)."))

    dd = an.daily(conn, f)
    left, right = st.columns([3, 1])
    metric = right.radio("Daily metric", ["clicks", "impressions", "ctr", "position"], format_func=str.capitalize)
    smooth = right.checkbox("7-day average", value=True)
    dd["value"] = dd[metric].rolling(7, min_periods=1).mean() if smooth else dd[metric]
    fig = px.line(dd, x="date", y="value", title=f"Daily {metric}", labels={"value": metric.capitalize(), "date": "Date"})
    if metric == "position":
        fig.update_yaxes(autorange="reversed")  # position 1 should be at the top
    if metric == "ctr":
        fig.update_yaxes(tickformat=".1%")
    left.plotly_chart(fig)

    mm = an.monthly(conn, f)
    fig = go.Figure()
    fig.add_bar(x=mm["month"], y=mm["clicks"], name="Clicks")
    fig.add_scatter(x=mm["month"], y=mm["impressions"], name="Impressions", yaxis="y2", mode="lines+markers")
    fig.update_layout(title="Monthly clicks and impressions", yaxis=dict(title="Clicks"),
                      yaxis2=dict(title="Impressions", overlaying="y", side="right"), legend=dict(orientation="h"))
    st.plotly_chart(fig)
    partial = mm[mm["days_with_data"] < 28]
    if len(partial):
        st.caption("Months with fewer than 28 days of data (" + ", ".join(partial["month"]) + ") are partial, so compare them with care.")

    with st.expander("What do these metrics mean?"):
        st.markdown("""
- **Clicks**: visits from Google search to your site.
- **Impressions**: times your page appeared in results (even if nobody scrolled to it).
- **CTR**: clicks ÷ impressions. A low CTR with a good position often means the title or description is not compelling.
- **Position**: where you rank on average. 1-3 is top of page one; 11-20 is page two.
- **Previous-period arrows**: the same number of days directly before your selected range.""")

# ---------------- queries ----------------
with tab_q:
    n = st.slider("Number of queries", 5, 50, 15, key="nq")
    qdf = an.by_query(conn, f)
    if qdf.empty:
        st.info("This dataset has no query information (or none matches the filters).")
    else:
        top = qdf.head(n)
        fig = px.bar(top.iloc[::-1], x="clicks", y="query", orientation="h", title=f"Top {len(top)} queries by clicks",
                     hover_data={"impressions": ":,", "ctr": ":.2%", "position": ":.1f"})
        st.plotly_chart(fig)
        st.markdown("**Position vs CTR**: queries ranking higher (left) usually get a higher CTR. Dots far below the trend have weak titles/snippets. Bubble size = impressions.")
        fig = px.scatter(qdf.dropna(subset=["position"]), x="position", y="ctr", size="impressions", hover_name="query",
                         labels={"position": "Average position", "ctr": "CTR"})
        fig.update_yaxes(tickformat=".0%")
        st.plotly_chart(fig)
        table(top, {"query": "Query", "clicks": "Clicks", "impressions": "Impressions", "ctr": "CTR (%)", "position": "Avg position"})

# ---------------- pages ----------------
with tab_p:
    n = st.slider("Number of pages", 5, 50, 10, key="np")
    pdf = an.by_page(conn, f)
    if pdf.empty:
        st.info("This dataset has no page information (or none matches the filters).")
    else:
        pdf["label"] = pdf["page"].map(short)
        top = pdf.head(n)
        melted = top.melt(id_vars="label", value_vars=["clicks", "impressions"], var_name="Metric", value_name="Count")
        fig = px.bar(melted, x="label", y="Count", color="Metric", barmode="group", log_y=True,
                     title="Clicks vs impressions per page (log scale)", labels={"label": "Page"})
        st.plotly_chart(fig)
        st.markdown("**Impressions vs CTR**: pages at the top-left have lots of visibility but few clicks. Bubble size = clicks.")
        fig = px.scatter(pdf, x="impressions", y="ctr", size="clicks", hover_name="label", labels={"ctr": "CTR", "impressions": "Impressions"})
        fig.add_hline(y=k["ctr"], line_dash="dash", annotation_text="site average CTR")
        fig.update_yaxes(tickformat=".1%")
        st.plotly_chart(fig)
        table(top.drop(columns="label"), {"page": "Page", "clicks": "Clicks", "impressions": "Impressions", "ctr": "CTR (%)", "position": "Avg position"})

# ---------------- insights ----------------
tables = {}
with tab_ins:
    st.write("These rules look at the **filtered** data. Change the thresholds to match the size of your site.")
    min_impr = st.slider("Minimum impressions to include", 10, 5000, 200, step=10,
                         help="Ignores rows with too little data to judge.")
    pdf, qdf = an.by_page(conn, f), an.by_query(conn, f)
    pnames = {"page": "Page", "clicks": "Clicks", "impressions": "Impressions", "ctr": "CTR (%)", "position": "Avg position",
              "missed_clicks": "Possible extra clicks"}
    qnames = {**pnames, "query": "Query"}

    st.subheader("1. Pages with high impressions but low clicks")
    st.caption(f"Pages with ≥ {min_impr} impressions and CTR below the site average ({pct(k['ctr'])}). "
               "Try a clearer title and a more compelling meta description. 'Possible extra clicks' is a rough estimate if CTR reached the site average.")
    tables["low_ctr_pages"] = an.low_ctr(pdf, min_impr, k["ctr"]) if not pdf.empty else pd.DataFrame()
    table(tables["low_ctr_pages"].head(15), pnames) if len(tables["low_ctr_pages"]) else st.info("No pages match these thresholds.")

    st.subheader("2. Queries with strong visibility but poor CTR")
    st.caption("Queries ranking in the top 10 (average position ≤ 10) with ≥ the minimum impressions, but CTR below the site average. "
               "These show up well yet get few clicks: review the snippet shown for them.")
    tables["low_ctr_queries"] = an.low_ctr(qdf, min_impr, k["ctr"], max_position=10) if not qdf.empty else pd.DataFrame()
    table(tables["low_ctr_queries"].head(15), qnames) if len(tables["low_ctr_queries"]) else st.info("No queries match these thresholds.")

    st.subheader("3. Pages with declining search performance")
    cc1, cc2 = st.columns(2)
    drop = cc1.slider("Minimum click drop (%)", 10, 80, 20, step=5) / 100
    prev_clicks = cc2.slider("Minimum clicks in the first half", 1, 200, 10)
    st.caption("The selected date range is split into two halves. Pages are listed if clicks in the second half fell by at least the chosen percentage. "
               "A positive position change means the page now ranks lower.")
    tables["declining"] = an.declining_pages(conn, f, prev_clicks, drop)
    table(tables["declining"].head(15), {"page": "Page", "clicks_before": "Clicks (1st half)", "clicks_after": "Clicks (2nd half)",
                                         "clicks_change_pct": "Change (%)", "impressions_before": "Impr. (1st)", "impressions_after": "Impr. (2nd)",
                                         "position_before": "Position (1st)", "position_after": "Position (2nd)", "position_change": "Position change"}) \
        if len(tables["declining"]) else st.info("No declining pages found (or the date range is shorter than 4 days).")

    st.subheader("4. Content optimisation opportunities")
    st.caption("Pages and queries ranking at position 8-20 (bottom of page one or page two) that already have impressions. "
               "Improving content depth, internal links or on-page SEO can move them into the top results.")
    tables["opportunities"] = an.striking_distance(pdf, min_impr) if not pdf.empty else pd.DataFrame()
    st.markdown("**Pages**")
    table(tables["opportunities"].head(15), pnames) if len(tables["opportunities"]) else st.info("No pages in positions 8-20 with enough impressions.")
    oq = an.striking_distance(qdf, min_impr) if not qdf.empty else pd.DataFrame()
    st.markdown("**Queries**")
    table(oq.head(15), qnames) if len(oq) else st.info("No queries in positions 8-20 with enough impressions.")
    st.caption("Insights are rule-based hints, not proof. Seasonality, ranking changes and small sample sizes can all cause these patterns.")

# ---------------- export ----------------
with tab_exp:
    rows = an.filtered_rows(conn, f)
    st.write(f"**{len(rows):,} rows** match your filters.")
    export = rows.copy()
    export["ctr"] = (export["ctr"] * 100).round(2).astype(str) + "%"
    prefix = "SAMPLE_" if is_sample else ""
    st.download_button("Download filtered data (CSV)", export.to_csv(index=False), f"{prefix}filtered_search_data.csv", "text/csv")
    report = an.build_summary_report(meta["name"], is_sample, f, k, pk if has_prev else None, tables)
    st.download_button("Download summary report (Markdown)", report, f"{prefix}seo_summary_report.md", "text/markdown")
    with st.expander("Preview report"):
        st.markdown(report)

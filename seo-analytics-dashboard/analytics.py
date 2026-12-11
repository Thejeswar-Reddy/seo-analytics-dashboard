"""analytics.py - SQL reports and business insights.

Numbers are calculated with SQL (SUM / GROUP BY). Pandas is used for the insight rules.
Definitions used everywhere:
  CTR       = total clicks / total impressions         (not an average of row CTRs)
  Position  = average position weighted by impressions (rows with more impressions count more)
"""
from dataclasses import dataclass, replace
from datetime import date, timedelta

import pandas as pd

NOT_PROVIDED = "(not provided)"

# The same metric columns are used by every report query.
METRICS_SQL = """
    SUM(clicks) AS clicks,
    SUM(impressions) AS impressions,
    CAST(SUM(clicks) AS REAL) / NULLIF(SUM(impressions), 0) AS ctr,
    SUM(CASE WHEN position IS NOT NULL THEN position * impressions END)
        / NULLIF(SUM(CASE WHEN position IS NOT NULL THEN impressions END), 0) AS position"""


@dataclass(frozen=True)
class Filters:
    dataset_id: int
    start: str = None          # 'YYYY-MM-DD'
    end: str = None
    pages: tuple = ()          # exact page URLs; empty = all pages
    query_text: str = ""       # case-insensitive "contains" match


def _where(f):
    """Build a parameterised WHERE clause (parameters stop SQL injection)."""
    sql, params = ["dataset_id = ?"], [f.dataset_id]
    if f.start:
        sql.append("date >= ?"); params.append(f.start)
    if f.end:
        sql.append("date <= ?"); params.append(f.end)
    if f.pages:
        sql.append(f"page IN ({','.join('?' * len(f.pages))})"); params.extend(f.pages)
    if f.query_text.strip():
        sql.append("LOWER(query) LIKE ?"); params.append(f"%{f.query_text.strip().lower()}%")
    return " AND ".join(sql), params


def _run(conn, select_sql, f):
    where, params = _where(f)
    return pd.read_sql_query(select_sql.format(where=where), conn, params=params)


def kpis(conn, f):
    df = _run(conn, f"SELECT {METRICS_SQL} FROM search_performance WHERE {{where}}", f)
    row = df.iloc[0]
    return {"clicks": int(row["clicks"] or 0), "impressions": int(row["impressions"] or 0),
            "ctr": float(row["ctr"] or 0.0), "position": None if pd.isna(row["position"]) else float(row["position"])}


def daily(conn, f):
    return _run(conn, f"SELECT date, {METRICS_SQL} FROM search_performance WHERE {{where}} GROUP BY date ORDER BY date", f)


def monthly(conn, f):
    return _run(conn, f"SELECT strftime('%Y-%m', date) AS month, COUNT(DISTINCT date) AS days_with_data, {METRICS_SQL} "
                      f"FROM search_performance WHERE {{where}} GROUP BY month ORDER BY month", f)


def by_query(conn, f, limit=None):
    sql = (f"SELECT query, {METRICS_SQL} FROM search_performance WHERE {{where}} "
           f"AND query <> '{NOT_PROVIDED}' GROUP BY query ORDER BY clicks DESC, impressions DESC")
    return _run(conn, sql + (f" LIMIT {int(limit)}" if limit else ""), f)


def by_page(conn, f, limit=None):
    sql = (f"SELECT page, {METRICS_SQL} FROM search_performance WHERE {{where}} "
           f"AND page <> '{NOT_PROVIDED}' GROUP BY page ORDER BY clicks DESC, impressions DESC")
    return _run(conn, sql + (f" LIMIT {int(limit)}" if limit else ""), f)


def filtered_rows(conn, f):
    """Raw filtered rows plus a calculated CTR column (used for the CSV export)."""
    df = _run(conn, "SELECT date, query, page, clicks, impressions, position FROM search_performance "
                    "WHERE {where} ORDER BY date, query, page", f)
    df.insert(5, "ctr", (df["clicks"] / df["impressions"].where(df["impressions"] > 0)).fillna(0.0))
    return df


def date_bounds(conn, f):
    row = conn.execute("SELECT MIN(date), MAX(date) FROM search_performance WHERE " + _where(f)[0], _where(f)[1]).fetchone()
    return row if row[0] else (None, None)


def previous_period(conn, f):
    """Filters for the period of equal length right before the selected one (None if no dates)."""
    start, end = date_bounds(conn, f)
    if not start:
        return None
    s, e = date.fromisoformat(f.start or start), date.fromisoformat(f.end or end)
    days = (e - s).days + 1
    prev_end = s - timedelta(days=1)
    return replace(f, start=(prev_end - timedelta(days=days - 1)).isoformat(), end=prev_end.isoformat())


# ---------------- Business insights ----------------

def low_ctr(df, min_impressions, site_ctr, max_position=None):
    """Rows (pages or queries) with many impressions but CTR below the site average.
    `missed_clicks` roughly estimates the extra clicks if CTR matched the site average."""
    out = df[(df["impressions"] >= min_impressions) & (df["ctr"] < site_ctr)].copy()
    if max_position is not None:
        out = out[out["position"] <= max_position]
    out["missed_clicks"] = (out["impressions"] * site_ctr - out["clicks"]).round().astype(int)
    return out.sort_values("missed_clicks", ascending=False).reset_index(drop=True)


def striking_distance(df, min_impressions, low=8.0, high=20.0):
    """Rows ranking just outside the top results (position 8-20) with real demand: good optimisation targets."""
    out = df[(df["impressions"] >= min_impressions) & df["position"].between(low, high)].copy()
    return out.sort_values("impressions", ascending=False).reset_index(drop=True)


def declining_pages(conn, f, min_previous_clicks=10, min_drop=0.2):
    """Compare the first and second half of the selected dates; list pages whose clicks fell by >= min_drop."""
    start, end = date_bounds(conn, f)
    if not start or (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 < 4:
        return pd.DataFrame()
    s, e = date.fromisoformat(f.start or start), date.fromisoformat(f.end or end)
    mid = s + timedelta(days=((e - s).days + 1) // 2)
    first = by_page(conn, replace(f, start=s.isoformat(), end=(mid - timedelta(days=1)).isoformat()))
    second = by_page(conn, replace(f, start=mid.isoformat(), end=e.isoformat()))
    m = first.merge(second, on="page", how="left", suffixes=("_before", "_after"))
    m[["clicks_after", "impressions_after"]] = m[["clicks_after", "impressions_after"]].fillna(0)
    m = m[m["clicks_before"] >= min_previous_clicks].copy()
    m["clicks_change_pct"] = (m["clicks_after"] - m["clicks_before"]) / m["clicks_before"]
    m["position_change"] = m["position_after"] - m["position_before"]  # positive = ranking got worse
    m = m[m["clicks_change_pct"] <= -min_drop]
    cols = ["page", "clicks_before", "clicks_after", "clicks_change_pct", "impressions_before",
            "impressions_after", "position_before", "position_after", "position_change"]
    return m[cols].sort_values("clicks_change_pct").reset_index(drop=True)


def build_summary_report(dataset_name, is_sample, f, k, prev_k, tables):
    """Markdown summary report. `tables` holds the insight DataFrames."""
    lines = [f"# SEO Search Performance Summary", ""]
    if is_sample:
        lines += ["> **SAMPLE DATA**: this report was created from the fictional demo dataset, not from real Search Console data.", ""]
    lines += [f"- Dataset: {dataset_name}", f"- Period: {f.start} to {f.end}",
              f"- Page filter: {len(f.pages)} selected" if f.pages else "- Page filter: all pages",
              f"- Query filter: contains '{f.query_text}'" if f.query_text.strip() else "- Query filter: none", "",
              "## Key metrics", "", "| Metric | Value |", "|---|---|",
              f"| Clicks | {k['clicks']:,} |", f"| Impressions | {k['impressions']:,} |", f"| CTR | {k['ctr']:.2%} |",
              f"| Average position | {k['position']:.1f} |" if k["position"] is not None else "| Average position | n/a |", ""]
    if prev_k and prev_k["impressions"]:
        change = (k["clicks"] - prev_k["clicks"]) / prev_k["clicks"] if prev_k["clicks"] else 0
        lines += [f"Compared with the previous period of equal length: clicks {change:+.1%}, "
                  f"CTR {(k['ctr'] - prev_k['ctr']) * 100:+.2f} percentage points.", ""]
    titles = {"low_ctr_pages": "Pages with high impressions but low CTR", "low_ctr_queries": "Queries with good ranking but poor CTR",
              "declining": "Pages with declining clicks", "opportunities": "Content optimisation opportunities (position 8-20)"}
    for key, title in titles.items():
        df = tables.get(key)
        lines += [f"## {title}", ""]
        if df is None or df.empty:
            lines += ["None found with the current thresholds.", ""]
            continue
        label = df.columns[0]
        for r in df.head(10).itertuples(index=False):
            d = r._asdict() if hasattr(r, "_asdict") else {}
            if key == "declining":
                lines.append(f"- {r[0]}: clicks {r[1]:.0f} -> {r[2]:.0f} ({r[3]:+.0%})")
            elif key == "opportunities":
                lines.append(f"- {r[0]}: {d['impressions']:,} impressions, position {d['position']:.1f}, CTR {d['ctr']:.2%}")
            else:
                lines.append(f"- {r[0]}: {d['impressions']:,} impressions, CTR {d['ctr']:.2%}, ~{d['missed_clicks']:,} possible extra clicks")
        lines.append("")
    lines += ["---", "Thresholds and the 'possible extra clicks' estimate are simple rules of thumb, not guarantees."]
    return "\n".join(lines)

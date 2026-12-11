"""data_processor.py - Read, validate and clean Google Search Console CSV data.

Expected content: one row per Date / Query / Page with Clicks and Impressions
(CTR and Position are optional columns). Everything is cleaned with Pandas.
"""
import re

import numpy as np
import pandas as pd

NOT_PROVIDED = "(not provided)"
KEYS = ["date", "query", "page"]

# Different Search Console exports name columns differently, so map them to one standard.
ALIASES = {
    "date": "date", "day": "date", "dates": "date",
    "query": "query", "queries": "query", "top queries": "query", "search query": "query",
    "page": "page", "pages": "page", "top pages": "page", "landing page": "page", "url": "page",
    "clicks": "clicks", "impressions": "impressions",
    "ctr": "ctr", "url ctr": "ctr",
    "position": "position", "average position": "position", "avg position": "position",
}


class DataValidationError(ValueError):
    """The uploaded file cannot be used; the message explains why."""


def calculate_ctr(clicks, impressions):
    """CTR = clicks / impressions as a fraction (0.05 = 5%). Returns 0 when impressions are 0."""
    clicks, impressions = np.asarray(clicks, dtype=float), np.asarray(impressions, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(impressions > 0, clicks / impressions, 0.0)
    return float(result) if result.ndim == 0 else result


def parse_ctr(series):
    """Convert values like '3.2%' or 0.032 to fractions. Unparseable values become NaN."""
    text = series.astype(str).str.strip()
    has_percent = text.str.endswith("%")
    nums = pd.to_numeric(text.str.rstrip("%").str.replace(",", "", regex=False), errors="coerce")
    return nums.where(~has_percent, nums / 100)


def load_csv(file_or_path):
    """Read a CSV into a DataFrame of strings. Raises DataValidationError for unreadable files."""
    try:
        return pd.read_csv(file_or_path, dtype=str, encoding="utf-8-sig", keep_default_na=False)
    except pd.errors.EmptyDataError:
        raise DataValidationError("The file is empty.")
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DataValidationError(f"The file is not a valid UTF-8 CSV: {exc}")


def standardize_columns(df):
    """Rename known column names (case-insensitive) to date/query/page/clicks/impressions/ctr/position."""
    rename = {}
    for col in df.columns:
        key = re.sub(r"\s+", " ", str(col).strip().lower())
        if key in ALIASES and ALIASES[key] not in rename.values():
            rename[col] = ALIASES[key]
    return df.rename(columns=rename)


def clean_dataframe(raw):
    """Validate and clean raw data. Returns (clean_df, report).

    Cleaning steps: standardise columns -> fill empty query/page -> parse dates ->
    parse numbers -> drop invalid rows -> merge duplicate rows.
    """
    df = standardize_columns(raw.copy())
    missing = [c for c in ("date", "clicks", "impressions") if c not in df.columns]
    if missing:
        raise DataValidationError(
            f"Missing required column(s): {', '.join(missing)}. Found columns: {', '.join(map(str, raw.columns))}.")
    if "query" not in df.columns and "page" not in df.columns:
        raise DataValidationError("The file needs a Query column, a Page column, or both.")

    report = {"rows_in": len(df), "missing_query_or_page_filled": 0, "dropped_invalid_date": 0,
              "dropped_invalid_numbers": 0, "dropped_clicks_exceed_impressions": 0,
              "missing_position": 0, "ctr_mismatches": 0, "duplicates_merged": 0, "rows_out": 0}
    if df.empty:
        raise DataValidationError("The file has headers but no data rows.")

    # Query / Page: strip spaces, replace empty values with a clear placeholder.
    for col in ("query", "page"):
        if col not in df.columns:
            df[col] = NOT_PROVIDED
        df[col] = df[col].fillna("").astype(str).str.strip()
        empty = df[col] == ""
        report["missing_query_or_page_filled"] += int(empty.sum())
        df.loc[empty, col] = NOT_PROVIDED

    # Date
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    bad_date = df["date"].isna()
    report["dropped_invalid_date"] = int(bad_date.sum())
    df = df[~bad_date].copy()

    # Numbers
    for col in ("clicks", "impressions"):
        df[col] = pd.to_numeric(df[col].astype(str).str.replace(",", "", regex=False), errors="coerce")
    bad_num = df["clicks"].isna() | df["impressions"].isna() | (df["clicks"] < 0) | (df["impressions"] < 0)
    report["dropped_invalid_numbers"] = int(bad_num.sum())
    df = df[~bad_num].copy()
    too_many = df["clicks"] > df["impressions"]  # impossible: more clicks than impressions
    report["dropped_clicks_exceed_impressions"] = int(too_many.sum())
    df = df[~too_many].copy()

    if "position" in df.columns:
        df["position"] = pd.to_numeric(df["position"], errors="coerce")
        df.loc[df["position"] < 1, "position"] = np.nan  # positions start at 1
    else:
        df["position"] = np.nan
    report["missing_position"] = int(df["position"].isna().sum())

    # If the file has a CTR column, check it against clicks / impressions (tolerance 0.5 percentage points).
    if "ctr" in df.columns:
        given = parse_ctr(df["ctr"])
        diff = (given - calculate_ctr(df["clicks"], df["impressions"])).abs()
        report["ctr_mismatches"] = int((diff > 0.005).sum())

    # Merge duplicates (same date + query + page): add clicks/impressions, weight position by impressions.
    df["_pos_x_impr"] = df["position"] * df["impressions"]
    df["_pos_weight"] = df["impressions"].where(df["position"].notna(), 0)
    grouped = df.groupby(KEYS, as_index=False).agg(
        clicks=("clicks", "sum"), impressions=("impressions", "sum"),
        _pos_x_impr=("_pos_x_impr", "sum"), _pos_weight=("_pos_weight", "sum"))
    report["duplicates_merged"] = len(df) - len(grouped)
    grouped["position"] = (grouped["_pos_x_impr"] / grouped["_pos_weight"]).where(grouped["_pos_weight"] > 0)
    grouped["date"] = grouped["date"].dt.strftime("%Y-%m-%d")
    clean = grouped[KEYS + ["clicks", "impressions", "position"]].astype({"clicks": int, "impressions": int})
    clean = clean.sort_values(KEYS).reset_index(drop=True)
    report["rows_out"] = len(clean)
    if clean.empty:
        raise DataValidationError("No valid rows remained after cleaning. Check the date and number formats.")
    return clean, report


def process_csv(file_or_path):
    """Convenience: load + clean in one call."""
    return clean_dataframe(load_csv(file_or_path))

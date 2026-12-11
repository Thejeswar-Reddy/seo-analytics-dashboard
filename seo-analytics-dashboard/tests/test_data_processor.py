import io
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from data_processor import (DataValidationError, calculate_ctr, clean_dataframe, load_csv, parse_ctr, process_csv)

MESSY = Path(__file__).parent / "messy_input.csv"


def raw(rows, cols=("Date", "Query", "Page", "Clicks", "Impressions", "Position")):
    return pd.DataFrame(rows, columns=list(cols)).astype(str)


class CtrTests(unittest.TestCase):
    def test_ctr_is_clicks_divided_by_impressions(self):
        self.assertAlmostEqual(calculate_ctr(5, 100), 0.05)
        self.assertAlmostEqual(calculate_ctr(1, 3), 1 / 3)

    def test_ctr_zero_impressions_is_zero(self):
        self.assertEqual(calculate_ctr(0, 0), 0.0)

    def test_ctr_vectorised(self):
        np.testing.assert_allclose(calculate_ctr([1, 2], [10, 0]), [0.1, 0.0])

    def test_parse_ctr_percent_and_fraction(self):
        out = parse_ctr(pd.Series(["3.2%", "0.5", "bad"]))
        self.assertAlmostEqual(out[0], 0.032)
        self.assertAlmostEqual(out[1], 0.5)
        self.assertTrue(np.isnan(out[2]))


class CleaningTests(unittest.TestCase):
    def test_column_aliases(self):
        df = raw([["2026-01-01", "a", "p", "1", "10", "2"]], ("Date", "Top queries", "Top pages", "Clicks", "Impressions", "Average position"))
        clean, _ = clean_dataframe(df)
        self.assertEqual(list(clean.columns), ["date", "query", "page", "clicks", "impressions", "position"])

    def test_missing_required_column(self):
        with self.assertRaises(DataValidationError):
            clean_dataframe(pd.DataFrame({"Date": ["2026-01-01"], "Clicks": ["1"]}))

    def test_needs_query_or_page(self):
        with self.assertRaises(DataValidationError):
            clean_dataframe(pd.DataFrame({"Date": ["2026-01-01"], "Clicks": ["1"], "Impressions": ["5"]}))

    def test_page_only_file_gets_placeholder_query(self):
        df = pd.DataFrame({"Date": ["2026-01-01"], "Page": ["/a"], "Clicks": ["1"], "Impressions": ["5"]})
        clean, _ = clean_dataframe(df)
        self.assertEqual(clean.loc[0, "query"], "(not provided)")

    def test_duplicates_merged_with_weighted_position(self):
        df = raw([["2026-01-01", "q", "/a", "10", "100", "3"], ["2026-01-01", "q", "/a", "5", "300", "7"]])
        clean, rep = clean_dataframe(df)
        self.assertEqual(len(clean), 1)
        self.assertEqual(rep["duplicates_merged"], 1)
        self.assertEqual((clean.loc[0, "clicks"], clean.loc[0, "impressions"]), (15, 400))
        self.assertAlmostEqual(clean.loc[0, "position"], (3 * 100 + 7 * 300) / 400)  # = 6.0

    def test_messy_file_report(self):
        clean, rep = process_csv(MESSY)
        self.assertEqual(rep["rows_in"], 8)
        self.assertEqual(rep["dropped_invalid_date"], 1)
        self.assertEqual(rep["dropped_invalid_numbers"], 1)          # clicks = 'abc'
        self.assertEqual(rep["dropped_clicks_exceed_impressions"], 1)
        self.assertEqual(rep["missing_query_or_page_filled"], 1)
        self.assertEqual(rep["duplicates_merged"], 1)
        self.assertEqual(rep["missing_position"], 1)
        self.assertEqual(rep["rows_out"], len(clean))
        self.assertEqual(len(clean), 4)

    def test_thousands_separator_parsed(self):
        clean, _ = process_csv(MESSY)
        row = clean[clean["page"].str.endswith("/c")].iloc[0]
        self.assertEqual((row["clicks"], row["impressions"]), (1200, 10000))

    def test_missing_position_stays_null(self):
        clean, _ = process_csv(MESSY)
        row = clean[clean["date"] == "2026-01-03"].iloc[0]
        self.assertTrue(pd.isna(row["position"]))

    def test_ctr_mismatch_detected(self):
        df = raw([["2026-01-01", "q", "/a", "10", "100", "3"]]).assign(CTR="50%")
        _, rep = clean_dataframe(df)
        self.assertEqual(rep["ctr_mismatches"], 1)

    def test_empty_and_header_only_files(self):
        with self.assertRaises(DataValidationError):
            load_csv(io.StringIO(""))
        with self.assertRaises(DataValidationError):
            clean_dataframe(load_csv(io.StringIO("Date,Query,Clicks,Impressions\n")))

    def test_all_rows_invalid(self):
        with self.assertRaises(DataValidationError):
            clean_dataframe(raw([["bad", "q", "/a", "1", "5", "2"]]))


if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest

import pandas as pd

import analytics as an
import database as db


def make_df(rows):
    return pd.DataFrame(rows, columns=["date", "query", "page", "clicks", "impressions", "position"])


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.conn = db.connect(os.path.join(self.dir.name, "t.db"))
        self.ds = db.create_dataset(self.conn, "t", "gsc")
        rows = [
            ("2026-01-01", "alpha", "/a", 10, 100, 2.0), ("2026-01-02", "alpha", "/a", 30, 300, 4.0),
            ("2026-01-15", "beta", "/b", 0, 200, 12.0), ("2026-02-01", "beta", "/b", 5, 100, None),
        ]
        db.insert_rows(self.conn, self.ds, make_df(rows))
        self.f = an.Filters(self.ds)

    def tearDown(self):
        self.conn.close()
        self.dir.cleanup()

    def test_kpis_use_totals(self):
        k = an.kpis(self.conn, self.f)
        self.assertEqual((k["clicks"], k["impressions"]), (45, 700))
        self.assertAlmostEqual(k["ctr"], 45 / 700)  # NOT the average of per-row CTRs
        # weighted position ignores the row with no position: (2*100 + 4*300 + 12*200) / 600
        self.assertAlmostEqual(k["position"], (200 + 1200 + 2400) / 600)

    def test_empty_filter_gives_zeros(self):
        k = an.kpis(self.conn, an.Filters(self.ds, start="2030-01-01"))
        self.assertEqual((k["clicks"], k["impressions"], k["ctr"]), (0, 0, 0.0))
        self.assertIsNone(k["position"])

    def test_date_filter(self):
        k = an.kpis(self.conn, an.Filters(self.ds, start="2026-01-01", end="2026-01-02"))
        self.assertEqual(k["clicks"], 40)

    def test_page_and_query_filters(self):
        self.assertEqual(an.kpis(self.conn, an.Filters(self.ds, pages=("/a",)))["clicks"], 40)
        self.assertEqual(an.kpis(self.conn, an.Filters(self.ds, query_text="BET"))["impressions"], 300)

    def test_sql_injection_text_is_harmless(self):
        k = an.kpis(self.conn, an.Filters(self.ds, query_text="'; DROP TABLE search_performance; --"))
        self.assertEqual(k["clicks"], 0)
        self.assertEqual(db.get_rows(self.conn, self.ds).shape[0], 4)

    def test_daily_and_monthly(self):
        self.assertEqual(len(an.daily(self.conn, self.f)), 4)
        m = an.monthly(self.conn, self.f)
        self.assertEqual(m["month"].tolist(), ["2026-01", "2026-02"])
        self.assertEqual(m["clicks"].tolist(), [40, 5])

    def test_by_page_and_query_sorted_by_clicks(self):
        self.assertEqual(an.by_page(self.conn, self.f)["page"].tolist(), ["/a", "/b"])
        self.assertEqual(an.by_query(self.conn, self.f, limit=1)["query"].tolist(), ["alpha"])

    def test_low_ctr_rule(self):
        pages = an.by_page(self.conn, self.f)
        site_ctr = an.kpis(self.conn, self.f)["ctr"]
        out = an.low_ctr(pages, min_impressions=150, site_ctr=site_ctr)
        self.assertEqual(out["page"].tolist(), ["/b"])      # /b: 5 clicks / 300 impressions < 6.4%
        self.assertEqual(out.loc[0, "missed_clicks"], round(300 * site_ctr - 5))

    def test_striking_distance(self):
        out = an.striking_distance(an.by_page(self.conn, self.f), min_impressions=100)
        self.assertEqual(out["page"].tolist(), ["/b"])      # position 12 is within 8-20

    def test_declining_pages(self):
        rows = [("2026-03-01", "q", "/down", 40, 400, 3.0), ("2026-03-02", "q", "/down", 40, 400, 3.0),
                ("2026-03-05", "q", "/down", 10, 400, 6.0), ("2026-03-06", "q", "/down", 10, 400, 6.0),
                ("2026-03-01", "q", "/up", 10, 100, 5.0), ("2026-03-06", "q", "/up", 30, 100, 4.0)]
        db.insert_rows(self.conn, self.ds, make_df(rows))
        f = an.Filters(self.ds, start="2026-03-01", end="2026-03-06")
        out = an.declining_pages(self.conn, f, min_previous_clicks=10, min_drop=0.2)
        self.assertEqual(out["page"].tolist(), ["/down"])
        self.assertAlmostEqual(out.loc[0, "clicks_change_pct"], -0.75)
        self.assertGreater(out.loc[0, "position_change"], 0)

    def test_previous_period(self):
        prev = an.previous_period(self.conn, an.Filters(self.ds, start="2026-01-15", end="2026-01-24"))
        self.assertEqual((prev.start, prev.end), ("2026-01-05", "2026-01-14"))

    def test_filtered_rows_include_ctr(self):
        df = an.filtered_rows(self.conn, self.f)
        self.assertAlmostEqual(df.loc[0, "ctr"], 0.1)


if __name__ == "__main__":
    unittest.main()

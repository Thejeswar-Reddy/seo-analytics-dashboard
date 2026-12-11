"""Generates the FICTIONAL demo dataset (sample_search_console_data.csv).

All numbers are simulated with a fixed random seed. The site 'sample-site.example'
does not exist. Do not treat this data as real search performance.
Run:  python sample_data/generate_sample_data.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
BASE = "https://sample-site.example"
DAYS = pd.date_range("2026-07-01", periods=90)

# page, [(query, impressions per day, typical position)], trend, ctr_factor
#  trend: change of traffic over the 90 days (-0.5 = falls by half); ctr_factor < 1 simulates a weak title/snippet
PAGES = [
    ("/blog/seo-basics", [("seo basics", 90, 4.5), ("what is seo", 140, 6.2), ("seo for beginners", 70, 5.0), ("seo tutorial", 40, 9.0)], 0.1, 1.0),
    ("/blog/keyword-research-guide", [("keyword research", 160, 7.5), ("how to do keyword research", 80, 5.5), ("free keyword tool", 120, 12.5)], 0.0, 0.9),
    ("/blog/meta-description-tips", [("meta description length", 150, 3.8), ("how to write meta description", 90, 4.2), ("meta description examples", 60, 8.5)], 0.0, 0.35),
    ("/blog/link-building-strategies", [("link building", 130, 11.5), ("backlink strategies", 70, 14.0), ("how to get backlinks", 85, 16.5)], -0.1, 0.9),
    ("/tools/seo-checker", [("seo checker", 110, 5.8), ("website seo audit", 95, 7.0), ("free seo audit tool", 75, 9.5)], -0.55, 1.0),
    ("/blog/core-web-vitals", [("core web vitals", 120, 8.8), ("improve lcp", 55, 10.5), ("page speed seo", 65, 13.0)], -0.45, 0.95),
    ("/blog/local-seo-checklist", [("local seo", 100, 9.2), ("local seo checklist", 60, 4.0), ("google business profile seo", 50, 15.0)], 0.5, 1.0),
    ("/pricing", [("seo tool pricing", 30, 3.0), ("sample site pricing", 20, 1.2)], 0.0, 1.0),
    ("/blog/technical-seo-audit", [("technical seo audit", 105, 6.5), ("technical seo checklist", 85, 3.5), ("crawl errors fix", 40, 12.0)], 0.2, 0.55),
    ("/", [("sample site", 45, 1.4), ("seo learning hub", 25, 3.5)], 0.0, 1.0),
]


def expected_ctr(position, factor):
    """Rough CTR curve: higher position -> higher CTR (simulation only)."""
    return max(0.004, 0.32 * np.exp(-0.33 * (position - 1))) * factor


rows = []
for path, queries, trend, ctr_factor in PAGES:
    for query, daily_impr, base_pos in queries:
        for i, day in enumerate(DAYS):
            progress = i / (len(DAYS) - 1)
            weekday = 0.65 if day.dayofweek >= 5 else 1.0          # less search traffic at weekends
            volume = daily_impr * (1 + trend * progress) * weekday
            impressions = int(rng.poisson(max(volume, 0.5)))
            if impressions == 0:
                continue
            position = max(1.0, base_pos - trend * 1.5 * progress + rng.normal(0, 0.5))  # falling traffic = worse rank
            clicks = int(rng.binomial(impressions, min(expected_ctr(position, ctr_factor), 0.9)))
            rows.append({"Date": day.strftime("%Y-%m-%d"), "Query": query, "Page": BASE + path,
                         "Clicks": clicks, "Impressions": impressions,
                         "CTR": f"{clicks / impressions:.2%}", "Position": round(position, 1)})

out = Path(__file__).parent / "sample_search_console_data.csv"
pd.DataFrame(rows).to_csv(out, index=False)
print(f"Wrote {len(rows)} rows to {out}")

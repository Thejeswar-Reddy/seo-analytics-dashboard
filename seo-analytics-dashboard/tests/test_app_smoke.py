"""Smoke test: runs the real Streamlit script headlessly and checks that it does not crash."""
import os
import tempfile
import unittest
from pathlib import Path

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # streamlit not installed
    AppTest = None

APP = str(Path(__file__).parent.parent / "app.py")


@unittest.skipIf(AppTest is None, "streamlit not installed")
class AppSmokeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["SEO_DB_PATH"] = os.path.join(self.tmp.name, "app.db")

    def tearDown(self):
        os.environ.pop("SEO_DB_PATH", None)
        self.tmp.cleanup()

    def test_empty_state_then_sample_data(self):
        at = AppTest.from_file(APP, default_timeout=60).run()
        self.assertFalse(at.exception)
        self.assertTrue(any("No data yet" in i.value for i in at.info))

        next(b for b in at.button if "SAMPLE" in b.label).click()
        at.run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(any("SAMPLE DATA" in w.value for w in at.warning))   # sample data is clearly labelled
        self.assertEqual(len(at.metric), 4)                                  # four KPI cards
        self.assertEqual(len(at.tabs), 5)


if __name__ == "__main__":
    unittest.main()

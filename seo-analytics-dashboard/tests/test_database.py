import os
import tempfile
import unittest

import pandas as pd

import database as db
from data_processor import process_csv
from tests.test_data_processor import MESSY


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.conn = db.connect(os.path.join(self.dir.name, "t.db"))
        self.clean, _ = process_csv(MESSY)

    def tearDown(self):
        self.conn.close()
        self.dir.cleanup()

    def test_tables_created(self):
        names = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"datasets", "search_performance"} <= names)

    def test_insert_and_retrieve(self):
        ds = db.create_dataset(self.conn, "my site", "gsc")
        inserted, updated = db.insert_rows(self.conn, ds, self.clean)
        self.assertEqual((inserted, updated), (len(self.clean), 0))
        got = db.get_rows(self.conn, ds)
        self.assertEqual(len(got), len(self.clean))
        self.assertEqual(got["clicks"].sum(), self.clean["clicks"].sum())

    def test_repeated_import_creates_no_duplicates(self):
        ds = db.create_dataset(self.conn, "my site", "gsc")
        db.insert_rows(self.conn, ds, self.clean)
        inserted, updated = db.insert_rows(self.conn, ds, self.clean)
        self.assertEqual((inserted, updated), (0, len(self.clean)))
        self.assertEqual(len(db.get_rows(self.conn, ds)), len(self.clean))

    def test_same_dataset_name_returns_same_id(self):
        self.assertEqual(db.create_dataset(self.conn, "a", "gsc"), db.create_dataset(self.conn, "a", "gsc"))

    def test_sample_and_real_names_cannot_mix(self):
        db.create_dataset(self.conn, "demo", "sample")
        with self.assertRaises(ValueError):
            db.create_dataset(self.conn, "demo", "gsc")

    def test_empty_name_rejected(self):
        with self.assertRaises(ValueError):
            db.create_dataset(self.conn, "  ", "gsc")

    def test_null_position_is_stored_as_null(self):
        ds = db.create_dataset(self.conn, "s", "gsc")
        db.insert_rows(self.conn, ds, self.clean)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM search_performance WHERE position IS NULL").fetchone()[0], 1)

    def test_datasets_are_separate_and_deletable(self):
        a, b = db.create_dataset(self.conn, "a", "gsc"), db.create_dataset(self.conn, "b", "gsc")
        db.insert_rows(self.conn, a, self.clean)
        db.insert_rows(self.conn, b, self.clean)
        db.delete_dataset(self.conn, a)
        self.assertEqual(len(db.get_rows(self.conn, a)), 0)
        self.assertEqual(len(db.get_rows(self.conn, b)), len(self.clean))
        listing = db.list_datasets(self.conn)
        self.assertEqual(listing["name"].tolist(), ["b"])


if __name__ == "__main__":
    unittest.main()

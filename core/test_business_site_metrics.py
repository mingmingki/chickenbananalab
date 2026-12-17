import sqlite3
import tempfile
from datetime import date
from pathlib import Path
from unittest import TestCase

from .business_site_metrics import blog_site_metrics


class BlogReadOnlyTests(TestCase):
    def test_missing_and_bad_db_are_unknown_not_created(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "missing.sqlite3"
            self.assertFalse(blog_site_metrics(date(2026,12,17), p)["connected"])
            self.assertFalse(p.exists())
            p.write_text("not a database")
            self.assertFalse(blog_site_metrics(date(2026,12,17), p)["connected"])

    def test_independent_site_counts_and_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "blog.sqlite3"
            with sqlite3.connect(p) as conn:
                conn.executescript("""
                CREATE TABLE core_post (is_published INTEGER, views INTEGER);
                INSERT INTO core_post VALUES(1,12),(0,3);
                CREATE TABLE core_sitedailyvisitor (day TEXT, visitor_key TEXT, visits INTEGER);
                INSERT INTO core_sitedailyvisitor VALUES('2026-12-17','synthetic-a',5),('2026-12-16','synthetic-b',7);
                CREATE TABLE core_aiautokeywordqueue (status TEXT);
                INSERT INTO core_aiautokeywordqueue VALUES('waiting'),('done');
                """)
            before = p.read_bytes()
            r = blog_site_metrics(date(2026,12,17), p)
            self.assertTrue(r["connected"])
            self.assertEqual((r["total"],r["published"],r["drafts"],r["views"]), (2,1,1,15))
            self.assertEqual((r["visits"],r["visitors"],r["waiting"],r["done"]), (5,1,1,1))
            self.assertNotIn("synthetic-a", str(r))
            self.assertEqual(before,p.read_bytes())

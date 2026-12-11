"""Tests for field-notes-formatter/scripts/l30_check.py.

Run from the repo root: python3 -m unittest discover tests
"""
import datetime as dt
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "field-notes-formatter", "scripts"))

import l30_check as c  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "last30days_nod.json")
OFFICIAL_X = "https://x.com/n8n_io/status/2120431328458076315?a=70Fg5NxR40buGQxwv4k&s=20"
REPO = "http://github.com/n8n-io/nod"


def load():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        c.main([FIXTURE, *argv])
    return out.getvalue()


class ParseTests(unittest.TestCase):
    def test_item_dates(self):
        self.assertEqual(c.parse_item_date("16 NOV 2026"), dt.date(2026, 11, 16))
        self.assertEqual(c.parse_item_date("[9 OCT 2026]"), dt.date(2026, 10, 9))
        self.assertEqual(c.parse_item_date("29-30 SEP 2026"), dt.date(2026, 9, 29))
        self.assertIsNone(c.parse_item_date("D MON YYYY"))

    def test_x_date_uses_pacific_time(self):
        # Posted 12 NOV 06:30 UTC, which is still 11 NOV in California.
        self.assertEqual(
            c.x_post_date("https://twitter.com/fan/status/2120766037816246272"),
            dt.date(2026, 11, 11),
        )

    def test_normalize_ignores_tracking_and_scheme(self):
        self.assertEqual(
            c.normalize(OFFICIAL_X),
            c.normalize("https://twitter.com/n8n_io/status/2120431328458076315"),
        )
        self.assertEqual(c.normalize(REPO), c.normalize("https://www.github.com/n8n-io/nod/"))
        self.assertEqual(
            c.normalize("https://www.youtube.com/watch?v=icSLXWKeElw&t=30"),
            c.normalize("https://youtu.be/icSLXWKeElw"),
        )

    def test_kinds(self):
        self.assertEqual(c.kind_of("https://arxiv.org/abs/2610.02665"), "paper")
        self.assertEqual(c.kind_of("https://huggingface.co/nvidia/x"), "huggingface")
        self.assertEqual(c.kind_of("https://old.reddit.com/r/x"), "reddit")
        self.assertEqual(c.kind_of("https://blog.example.com/post"), "web")

    def test_whole_word_match(self):
        self.assertTrue(c.matches({"title": "Introducing Nod"}, ["nod"]))
        self.assertFalse(c.matches({"title": "Node.js 26 released"}, ["nod"]))
        self.assertTrue(c.matches({"title": "Qwen3.5-Max is out"}, ["Qwen3.5"]))


class CheckTests(unittest.TestCase):
    def test_flags_earlier_mention(self):
        out = run("--date", "11 NOV 2026", "--links", OFFICIAL_X, REPO, "--match", "Nod")
        self.assertIn("2 days BEFORE the item date (11 NOV 2026)", out)
        self.assertIn("9 NOV 2026", out)

    def test_unrelated_results_are_filtered(self):
        out = run("--match", "Nod")
        self.assertIn("7 of 8", out)
        self.assertNotIn("nodejs", out)

    def test_reports_failed_sources(self):
        out = run()
        self.assertIn("youtube (timeout)", out)
        self.assertNotIn("polymarket (no-results)", out)

    def test_pasted_links_found(self):
        out = run("--links", OFFICIAL_X, REPO, "https://example.com/missing")
        self.assertIn("[1] X post by @n8n_io, dated 11 NOV 2026 · found by last30days", out)
        self.assertIn("[2] GitHub, dated 11 NOV 2026 · found by last30days", out)
        self.assertIn("[3] web page (example.com) · not in last30days results", out)

    def test_pasted_links_not_offered_again(self):
        out = run("--links", OFFICIAL_X, REPO, "--match", "Nod")
        other = out.split("Other sources found")[1]
        self.assertNotIn("n8n_io", other)
        self.assertNotIn("github.com/n8n-io/nod", other)
        # Discussion threads are never offered as sources.
        self.assertNotIn("reddit.com", other)
        self.assertNotIn("ycombinator", other)
        self.assertIn("techcrunch.com", other)

    def test_matching_date(self):
        report = load()
        report["results"] = [r for r in report["results"] if r["candidate_id"] in ("c1", "c3")]
        out = c.check(report, dt.date(2026, 11, 11), [OFFICIAL_X], ["Nod"])
        self.assertIn("matches the item date (11 NOV 2026)", out)

    def test_later_mention(self):
        report = load()
        report["results"] = [r for r in report["results"] if r["candidate_id"] == "c4"]
        out = c.check(report, dt.date(2026, 11, 11), [], [])
        self.assertIn("nothing found before the item date", out)

    def test_no_item_date(self):
        out = run("--match", "Nod")
        self.assertIn("the item has no date yet; the earliest mention is 9 NOV 2026", out)

    def test_empty_report(self):
        out = c.check({"results": [], "source_status": {"x": "auth-failed"}}, dt.date(2026, 11, 11))
        self.assertIn("x (auth-failed)", out)
        self.assertIn("no dated results to compare", out)

    def test_rejects_bad_date(self):
        with self.assertRaises(SystemExit):
            run("--date", "next tuesday")


if __name__ == "__main__":
    unittest.main()

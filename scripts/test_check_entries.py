import unittest
from pathlib import Path

from check_entries import check_repeats, collect_urls, work_url


class RepeatTests(unittest.TestCase):
    mirror = "https://courses.cs.duke.edu/spring15/cps210/readings/spanner-osdi2012.pdf"
    official = "https://research.google/pubs/spanner-googles-globally-distributed-database-2/"

    def test_arxiv_html_pdf_and_abs_are_one_work(self):
        for url in (
            "https://arxiv.org/html/2411.15100v2#S3",
            "https://export.arxiv.org/pdf/2411.15100v3.pdf",
            "http://www.arxiv.org/abs/2411.15100?utm_source=test",
        ):
            self.assertEqual(work_url(url), "https://arxiv.org/abs/2411.15100")

    def test_known_mirror_hits_candidate_check_and_history_check(self):
        first = (Path("2026-11-29.json"), {"items": [{"url": self.mirror}]})
        second = (Path("2026-12-08.json"), {"items": [{"url": self.official}]})
        self.assertIn(work_url(self.official), collect_urls([first]))
        errors = []
        check_repeats([first, second], errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("already used on 2026-11-29", errors[0])

    def test_unrelated_papers_are_distinct(self):
        self.assertNotEqual(work_url(self.official), work_url("https://arxiv.org/abs/2411.15100"))

    def test_legacy_exception_does_not_allow_a_new_repeat(self):
        url = "https://go.dev/doc/gc-guide"
        days = [(Path(date + ".json"), {"items": [{"url": url}]})
                for date in ("2026-11-25", "2026-12-03", "2026-12-08")]
        errors = []
        check_repeats(days, errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("2026-12-08", errors[0])


if __name__ == "__main__":
    unittest.main()

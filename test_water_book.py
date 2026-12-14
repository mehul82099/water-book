import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import water_book as wb


def run(path, *argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = wb.main(["--file", path] + list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "book.json")

    def r(self, *argv):
        return run(self.path, *argv)


class Parsing(unittest.TestCase):
    def test_kl(self):
        self.assertEqual(wb.parse_kl("1234.567"), 1234567)
        self.assertEqual(wb.fmt_kl(3250), "3.250 kL")

    def test_kl_rejects(self):
        for bad in ("-1", "abc", "1.2345", "NaN"):
            with self.assertRaises(wb.BookError):
                wb.parse_kl(bad)

    def test_people(self):
        self.assertEqual(wb.parse_people("3"), 3)
        with self.assertRaises(wb.BookError):
            wb.parse_people("-1")

    def test_per_person_day(self):
        # 3.250 kL in 7 days for 2 people = 3250 L / 14 = 232.14 L/person/day
        self.assertAlmostEqual(wb.per_person_day(3250, 2, 7), 232.142857, places=4)
        self.assertIsNone(wb.per_person_day(3250, None, 7))
        self.assertIsNone(wb.per_person_day(3250, 2, 0))

    def test_slug(self):
        self.assertEqual(wb.slug("A-101 (3BHK)"), "a-101-3bhk")


class Flats(Base):
    def test_add_flat(self):
        code, out, _ = self.r("flat", "A-101", "--people", "2")
        self.assertEqual(code, 0)
        self.assertIn("flat a-101: A-101, 2 people", out)

    def test_flat_without_people(self):
        _, out, _ = self.r("flat", "A-101")
        self.assertIn("flat a-101: A-101\n", out)

    def test_duplicate_flat(self):
        self.r("flat", "A-101")
        code, _, err = self.r("flat", "a-101", "--people", "2")
        self.assertEqual(code, 2)
        self.assertIn("already exists", err)


class Readings(Base):
    def setUp(self):
        super().setUp()
        self.r("flat", "A-101", "--people", "2")

    def test_reading(self):
        code, out, _ = self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "120.500")
        self.assertEqual(code, 0)
        self.assertIn("reading m1 for a-101: 120.500 kL on 2026-12-01", out)

    def test_unknown_flat(self):
        code, _, err = self.r("reading", "Ghost", "--on", "2026-12-01", "--kl", "1")
        self.assertEqual(code, 2)
        self.assertIn("add it first", err)

    def test_backwards_reading(self):
        self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "120.500")
        code, _, err = self.r("reading", "A-101", "--on", "2026-12-08", "--kl", "119.000")
        self.assertEqual(code, 2)
        self.assertIn("below the previous reading", err)

    def test_same_date_reading(self):
        self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "120.500")
        code, _, err = self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "121.000")
        self.assertEqual(code, 2)
        self.assertIn("already has a reading", err)


class Report(Base):
    def setUp(self):
        super().setUp()
        # A-101: 2 people, 3.250 kL in 7 days = 232 L/person/day
        self.r("flat", "A-101", "--people", "2")
        self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "120.000")
        self.r("reading", "A-101", "--on", "2026-12-08", "--kl", "123.250")
        # B-202: 3 people, 3.500 kL in 7 days = 167 L/person/day
        self.r("flat", "B-202", "--people", "3")
        self.r("reading", "B-202", "--on", "2026-12-01", "--kl", "98.000")
        self.r("reading", "B-202", "--on", "2026-12-08", "--kl", "101.500")
        # C-303: 4 people, nothing used
        self.r("flat", "C-303", "--people", "4")
        self.r("reading", "C-303", "--on", "2026-12-01", "--kl", "55.000")
        self.r("reading", "C-303", "--on", "2026-12-08", "--kl", "55.000")

    def test_consumption_and_totals(self):
        code, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertEqual(code, 0)
        self.assertIn("a-101 (A-101): 3.250 kL in 7 days, 232 L/person/day (2 people)", out)
        self.assertIn("b-202 (B-202): 3.500 kL in 7 days, 167 L/person/day (3 people)", out)
        self.assertIn("building total: 6.750 kL across 3 flats", out)

    def test_average_and_high_use(self):
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        # average of 232, 167 and 0 = 133 L/person/day
        self.assertIn("average per person per day: 133 L", out)
        self.assertIn("! HIGH USE: a-101 at 232 L per person per day, 75% above the building average", out)
        self.assertNotIn("! HIGH USE: b-202", out)

    def test_leak_suspect(self):
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertIn("! LEAK SUSPECT OR NO USE: c-303 used nothing in 7 days with 4 people", out)

    def test_high_percent_threshold(self):
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08",
                           "--high-percent", "100")
        self.assertNotIn("HIGH USE", out)

    def test_partial_period(self):
        self.r("flat", "D-404", "--people", "1")
        self.r("reading", "D-404", "--on", "2026-12-03", "--kl", "10.000")
        self.r("reading", "D-404", "--on", "2026-12-08", "--kl", "10.500")
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertIn("d-404 (D-404): 0.500 kL in 5 days", out)
        self.assertIn("! PARTIAL PERIOD: d-404 first reading is on 2026-12-03, so it covers 5 days", out)

    def test_no_reading_in_window(self):
        self.r("flat", "E-505")
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertIn("no usable reading in this window:", out)
        self.assertIn("e-505 (E-505)", out)

    def test_single_reading_only(self):
        self.r("flat", "F-606")
        self.r("reading", "F-606", "--on", "2026-12-08", "--kl", "5.000")
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertIn("f-606 (F-606)", out)

    def test_flat_filter(self):
        _, out, _ = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08", "A-101")
        self.assertIn("a-101", out)
        self.assertNotIn("b-202", out)

    def test_bad_window(self):
        code, _, err = self.r("report", "--from", "2026-12-08", "--to", "2026-12-01")
        self.assertEqual(code, 2)
        self.assertIn("is before", err)

    def test_empty_book(self):
        empty = os.path.join(self.dir.name, "empty.json")
        code, out, _ = run(empty, "report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertEqual(code, 0)
        self.assertIn("no flats yet", out)
        self.assertFalse(os.path.exists(empty))

    def test_report_is_read_only(self):
        with open(self.path, "rb") as fh:
            before = fh.read()
        self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), before)


class Durability(Base):
    def test_failed_write_keeps_old_file(self):
        self.r("flat", "A-101")
        with open(self.path, "rb") as fh:
            before = fh.read()
        with mock.patch("os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                run(self.path, "flat", "B-202")
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), before)
        leftovers = [n for n in os.listdir(self.dir.name) if n.startswith(".water-book-")]
        self.assertEqual(leftovers, [])

    def test_corrupt_file(self):
        with open(self.path, "w") as fh:
            fh.write("{not json")
        code, _, err = self.r("report", "--from", "2026-12-01", "--to", "2026-12-08")
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_store_shape(self):
        self.r("flat", "A-101", "--people", "2")
        self.r("reading", "A-101", "--on", "2026-12-01", "--kl", "120.5")
        with open(self.path) as fh:
            data = json.load(fh)
        self.assertEqual(data["readings"][0]["litres"], 120500)
        self.assertEqual(data["next_reading"], 2)

    def test_missing_required_arg_exit_2(self):
        self.assertEqual(self.r("reading", "A-101")[0], 2)


if __name__ == "__main__":
    unittest.main()

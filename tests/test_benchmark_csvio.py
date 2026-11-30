"""Tests for the CSV conventions of the measurement files (benchmark/bench/csvio.py, plan §4.7 "Common
rules", issue #90 AC19)."""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench.csvio import Column, CsvFormatError, CsvValueError, format_value, read_rows, render_csv, write_atomic  # noqa: E402

MARKER = "FREE-TEXT-MUST-NOT-LEAK"
COLUMNS = (
    Column("run_id", "id", pattern=re.compile(r"^[A-Za-z0-9_-]{1,32}$"), nullable=False),
    Column("status", "vocab", vocab=("finished", "error")),
    Column("count", "int"),
    Column("cost", "float"),
    Column("ok", "bool"),
    Column("day", "date"),
)


class FormatTests(unittest.TestCase):
    def test_values_follow_the_common_rules(self) -> None:
        text = render_csv(COLUMNS, [
            {"run_id": "r1", "status": "finished", "count": 0, "cost": 0.1 + 0.2, "ok": True, "day": "2026-11-29"},
            {"run_id": "r2", "count": -3, "cost": 12, "ok": False},
            {"run_id": "r3", "cost": 1e-9},
            {"run_id": "r4", "cost": 123456789.5},
        ])

        self.assertEqual(text, "run_id,status,count,cost,ok,day\n"
                               "r1,finished,0,0.3,true,2026-11-29\n"
                               "r2,,-3,12,false,\n"
                               "r3,,,0,,\n"
                               "r4,,,123456789.5,,\n")

    def test_ac19_invalid_values_are_refused_without_repeating_them(self) -> None:
        cases = {
            "run_id": MARKER + " text",
            "status": MARKER,
            "count": 1.5,
            "cost": float("nan"),
            "ok": "true",
            "day": "2026-02-30",
        }

        for name, value in cases.items():
            with self.subTest(column=name), self.assertRaises(CsvValueError) as raised:
                render_csv(COLUMNS, [{"run_id": "r1", name: value}])

            self.assertIn(f"row 1: column {name}", str(raised.exception))
            self.assertNotIn(MARKER, str(raised.exception))

        # `$` alone would accept a trailing newline.
        for name, value in (("run_id", "r1\n"), ("day", "2026-11-29\n")):
            with self.subTest(trailing_newline=name), self.assertRaises(CsvValueError):
                render_csv(COLUMNS, [{"run_id": "r1", name: value}])

        for value in (True, float("inf")):
            with self.assertRaises(CsvValueError):
                format_value(Column("n", "int" if value is True else "float"), value)

    def test_required_unknown_and_misdeclared_columns(self) -> None:
        with self.assertRaises(CsvValueError):
            render_csv(COLUMNS, [{"status": "error"}])

        with self.assertRaises(CsvValueError):
            render_csv(COLUMNS, [{"run_id": "r1", MARKER: 1}])

        for kwargs in ({"kind": "text"}, {"kind": "id"}, {"kind": "vocab"}):
            with self.assertRaises(ValueError):
                Column("x", **kwargs)


class FileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-csvio-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_atomic_write_replaces_the_file_and_leaves_nothing_on_failure(self) -> None:
        path = self.tmp / "out.csv"
        path.write_text("old\n")
        write_atomic(path, "new\n")

        self.assertEqual(path.read_text(), "new\n")

        with mock.patch("bench.csvio.os.replace", side_effect=OSError("simulated")), self.assertRaises(OSError):
            write_atomic(path, "newer\n")

        self.assertEqual(path.read_text(), "new\n")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["out.csv"])

    def test_read_rows_requires_the_exact_header(self) -> None:
        path = self.tmp / "in.csv"
        path.write_text("a,b\n1,2\n\n3,4\n")

        self.assertEqual(read_rows(path, ("a", "b")), [(2, {"a": "1", "b": "2"}), (4, {"a": "3", "b": "4"})])

        for text, header, field in (("", ("a",), "header"), ("a\n", ("a", "b"), "b"), ("b,a\n", ("a", "b"), "header"),
                                    ("a,b,c\n", ("a", "b"), "header"), ("a,b\n1\n", ("a", "b"), "row")):
            path.write_text(text)

            with self.subTest(text=text), self.assertRaises(CsvFormatError) as raised:
                read_rows(path, header)

            self.assertEqual(raised.exception.field, field)


if __name__ == "__main__":
    unittest.main()

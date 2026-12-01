"""Tests of process-metrics/pm_report.py: the command, its inputs, the empty report and the two languages (issue #84)."""

from __future__ import annotations

import contextlib
import copy
import io
import os
import re
import shutil
import string
import subprocess
import sys
import unittest
from unittest import mock

from process_metrics_report_support import (
    AS_OF,
    EXTRACTOR_DIR,
    FILES,
    LANGUAGES,
    MONTH,
    OTHER_MODEL,
    PRICES,
    REPO_ROOT,
    Extraction,
    ReportTestCase,
    bug,
    effort,
    escaped,
    estimate,
    estimation,
    finding,
    invocation,
    issue,
    markdown_tables,
    not_run,
    numbers,
)
from process_metrics_support import (
    CONFIG,
    REPO,
    ExtractorTestCase,
    at,
    board,
    comment,
    defect,
    header,
    issue_line,
    line,
    reference,
    reply,
    resolution,
    said,
    transition,
)
from process_metrics_support import bug as record_bug
from process_metrics_support import estimate as record_estimate
from process_metrics_support import invocation as record
from process_metrics_support import issue as record_issue

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_catalog_en  # noqa: E402
import pm_catalog_pt  # noqa: E402
import pm_dataset  # noqa: E402
import pm_report  # noqa: E402
import pm_runs  # noqa: E402

CATALOGS = {"en": pm_catalog_en.CATALOG, "pt-BR": pm_catalog_pt.CATALOG}
SECRET = "leaked-value"
# Texts that are the same in both languages: metric ids, names of counters and symbols.
SHARED_TEXTS = {"col_n", "col_n_m4", "col_n_m1", "col_quartiles", "col_tokens", "col_tokens_n", "col_tokens_quartiles",
                "col_undecided", "col_issue"}
EMPTY = Extraction()


def small() -> Extraction:
    """The issue of the specification's example, a second one and an escaped defect."""
    return Extraction(
        [issue(101, records_valid=45, records_rejected=5), issue(102, eff_eligible=False, estimate_before_doing=False)],
        [
            effort(101, "dev", 1, minutes=30, usd=0.9, tokens=(1, 2, 3, 4), **estimate(40, 1, 100000, 1.25, 1.5, 1.2)),
            effort(101, "dev", 2, minutes=20, usd=0.6, tokens=(1, 2, 3, 4)),
            effort(101, "reviewer", 1, minutes=5, usd=0.25, tokens=(1, 2, 3, 4), **estimate(10, 0.25, 20000, 0.5, 1, 1.5)),
            not_run(101, "qa"),
            effort(102, "qa", minutes=10, usd=0.5),
            estimation(101, "dev", 6),
        ],
        [bug(102, 1), finding(102, 2, "qa", "improvement", resolution="applied")],
        [escaped(102, 101, "2026-11-20T00:00:00Z")],
        [invocation(101), invocation(101, "reviewer"), invocation(102, "qa"), invocation(None)],
    )


def full() -> Extraction:
    """Two months, two series, five issues in each, every section with values."""
    issues, roles, findings, defects, runs = [], [], [], [], []

    for number in range(1, 13):
        month = 10 if number < 6 else 11
        issues.append(issue(number, homologated=f"2026-{month}-10T14:00:00Z", first_doing_at=f"2026-{month}-10T10:00:00Z",
                            cycles=2, records_valid=8, records_rejected=number % 3, closed_at=f"2026-{month}-12T00:00:00Z"))
        ratio = number / 5
        roles += [
            effort(number, "dev", minutes=40 * ratio, usd=ratio, tokens=(10, 20, 30, 40),
                   **estimate(40, 1, 1000, ratio, ratio, ratio)),
            effort(number, "reviewer", minutes=number, usd=None if number == 7 else 0.5, checks_run=1, checks_blocked=1),
            effort(number, "security-reviewer", 2, minutes=number, usd=0.5, planned="unplanned"),
            effort(number, "qa", 2, minutes=5, usd=0.5, checks_run=4, checks_blocked=number % 2),
            not_run(number, "db-reviewer"),
            *(estimation(number, role, 2, 0.1) for role in ("dev", "db-reviewer")),
        ]
        findings += [finding(number, 1, severity="high", resolution="rejected", reason="wrong"),
                     finding(number, 2, "security-reviewer", "improvement", resolution="applied"),
                     bug(number, 3, "exception", resolution="open")]
        model = OTHER_MODEL if number == 12 else None
        runs += [invocation(number, role, f"2026-{month}-10T10:00:00.000Z", f"2026-{month}-10T11:00:00Z",
                            human_wait_min=1.5, cycle=cycle, **({"model_id": model} if model else {}))
                 for role, cycle in (("dev", 1), ("reviewer", 1), ("security-reviewer", 2), ("qa", 2))]

    issues += [issue(20, "p2", homologated=None), issue(21, closed_reason="not_planned")]
    defects += [escaped(20, None, "2026-11-05T00:00:00Z", "no_origin")]
    defects[0]["repo_alias"] = "p2"
    defects += [escaped(21, 6, "2026-11-30T00:00:00Z")]

    return Extraction(issues, roles, findings, defects, runs)


class CommandTests(ReportTestCase):
    def test_ac19_writes_one_private_file_per_language(self) -> None:
        self.report(small())
        files = sorted(path.name for path in self.out.iterdir())
        self.assertEqual(files, [f"report-{MONTH}.en.md", f"report-{MONTH}.pt-BR.md"])
        self.assertEqual({(self.out / name).stat().st_mode & 0o777 for name in files}, {0o600})
        self.assertEqual(self.stdout, "files: 2\nissues: 2\ncohort: 2\nmonths: 1\n")

    def test_ac19_input_and_output_may_be_the_same_directory(self) -> None:
        self.out = self.csv
        self.report(small())
        self.assertEqual(len(list(self.csv.iterdir())), 7)

    def test_ac19_the_first_language_is_not_written_when_the_second_fails(self) -> None:
        EMPTY.write(self.csv)
        broken = {**CATALOGS["pt-BR"]}
        del broken["heading_flow"]

        with mock.patch.dict(pm_report.LANGUAGES, {"pt-BR": broken}):
            self.assertEqual(self.run_main(*self.argv()), 3)

        self.assertEqual((self.stderr, list(self.out.iterdir())), ("error: internal: KeyError\n", []))

    def test_ac20_usage_errors_show_no_value(self) -> None:
        EMPTY.write(self.csv)
        cases = {
            "error: month: invalid\n": [{"month": SECRET}, {"month": "2026-13"}, {"month": "0000-01"},
                                        {"month": "9999-12"}, {"month": "2026-1"}, {"month": "２026-11"}],
            "error: as-of: invalid\n": [{"as_of": SECRET}, {"as_of": "2026-02-30"}, {"as_of": "2026-12-31T00:00:00Z"}],
            "error: month: after_as_of\n": [{"month": "2027-01"}],
        }

        for message, values in cases.items():
            for changed in values:
                with self.subTest(changed=changed):
                    self.assert_refused(message, *self.argv(**changed))
                    self.assertNotIn(SECRET, self.stderr)

        for seed in ("-1", "1.5", "x", "", "9" * 19, "٣"):
            with self.subTest(seed=seed):
                self.assert_refused("error: seed: not_a_non_negative_integer\n", *self.argv(), f"--seed={seed}")

    def test_ac19_missing_and_unknown_options_show_names_only(self) -> None:
        for argv, options in (((), " (--input, --out, --month, --as-of)"), ((*self.argv(), "--public", SECRET), "")):
            with self.subTest(argv=argv):
                err = io.StringIO()

                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                    pm_report.main([str(arg) for arg in argv])

                self.assertEqual(caught.exception.code, 2)
                self.assertNotIn(SECRET, err.getvalue())
                self.assertEqual(err.getvalue().splitlines()[-1], f"error: arguments: missing_or_invalid{options}")

        usage = subprocess.run([sys.executable, str(EXTRACTOR_DIR / "pm_report.py"), "--public", SECRET],
                               capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(usage.returncode, 2)
        self.assertNotIn(SECRET, usage.stderr)
        self.assertIn("error: arguments: missing_or_invalid (--input, --out, --month, --as-of)", usage.stderr)

    def test_ac20_the_day_of_the_export_cannot_precede_the_data(self) -> None:
        later = "2026-12-05T00:00:00Z"
        cases = (
            Extraction([issue(1, homologated=later)]),
            Extraction([issue(1, last_to_homologation_at=later)]),
            Extraction([issue(1, closed_at=later)]),
            Extraction([issue(1), issue(2)], defects=[escaped(2, None, later, "no_origin")]),
        )

        for extraction in cases:
            extraction.write(self.csv)
            self.assert_refused("error: as-of: as_of_before_data\n", *self.argv(as_of="2026-12-04"))
            self.assertEqual(self.run_main(*self.argv(as_of="2026-12-05")), 0, self.stderr)

            for path in self.out.iterdir():
                path.unlink()

    def test_ac21_refused_directories(self) -> None:
        EMPTY.write(self.csv)
        (self.tmp / "file").write_text("")
        (self.tmp / "link").symlink_to(self.csv)
        (self.tmp / "git/.git").mkdir(parents=True)
        (self.tmp / "git/in").mkdir()

        for name, category in (("file", "missing_or_not_a_directory"), ("link", "missing_or_not_a_directory"),
                               ("none", "missing_or_not_a_directory"), ("git/in", "inside_git_repository")):
            for option, place in (("--input", "input"), ("--out", "out")):
                with self.subTest(name=name, option=option):
                    argv = self.argv()
                    argv[argv.index(option) + 1] = self.tmp / name
                    self.assert_refused(f"error: {place}: {category}\n", *argv)

    def test_ac21_refused_files(self) -> None:
        EMPTY.write(self.csv)

        for name in FILES:
            content = (self.csv / name).read_text()
            (self.csv / name).unlink()
            self.assert_refused(f"error: {name}: missing_unreadable_or_link\n")
            os.mkfifo(self.csv / name)
            self.assert_refused(f"error: {name}: not_a_regular_file\n")
            (self.csv / name).unlink()
            (self.tmp / "target").write_text(content)
            (self.csv / name).symlink_to(self.tmp / "target")
            self.assert_refused(f"error: {name}: missing_unreadable_or_link\n")
            (self.csv / name).unlink()
            (self.csv / name).write_text(content)

        (self.out / f"report-{MONTH}.en.md").mkdir()
        self.assertEqual(self.run_main(*self.argv()), 2)
        self.assertEqual(self.stderr, "error: out: existing_output_not_a_regular_file\n")

    def test_an_unwritable_output_is_an_input_error(self) -> None:
        EMPTY.write(self.csv)

        with mock.patch.object(pm_report, "write_atomic", side_effect=OSError(SECRET)):
            self.assert_refused("error: out: not_writable\n")

    def test_ac26_runs_optimized_and_is_deterministic(self) -> None:
        texts = self.report(full())

        for flags in ((), ("-OO",)):
            for path in self.out.iterdir():
                path.unlink()

            result = subprocess.run([sys.executable, *flags, str(EXTRACTOR_DIR / "pm_report.py"), *map(str, self.argv())],
                                    capture_output=True, text=True, timeout=120, check=False)
            self.assertEqual((result.returncode, result.stderr), (0, ""))

            for language in LANGUAGES:
                self.assertEqual((self.out / f"report-{MONTH}.{language}.md").read_text(encoding="utf-8"), texts[language])


class InputTests(ReportTestCase):
    def refuse(self, message: str, extraction: Extraction) -> None:
        extraction.write(self.csv)
        self.assert_refused(f"error: {message}\n")

    def replace_text(self, name: str, old: str, new: str) -> None:
        EMPTY.write(self.csv)
        small().write(self.csv)
        text = (self.csv / name).read_text()
        self.assertIn(old, text)
        (self.csv / name).write_text(text.replace(old, new, 1))

    def test_ac22_earlier_headers_and_wrong_rows_are_refused(self) -> None:
        removed = {"issues.csv": ("first_to_homologation_at", "first_to_homologation_source", "escaped_tracked"),
                   "role_effort.csv": ("checks_run", "checks_blocked")}

        for name, columns in FILES.items():
            names = [column.name for column in columns]
            headers = [names[:-1], [*names, "extra"], [names[1], names[0], *names[2:]],
                       [column for column in names if column not in removed.get(name, (names[0],))]]

            for changed in headers:
                with self.subTest(file=name, header=changed):
                    small().write(self.csv)
                    (self.csv / name).write_text(",".join(changed) + "\n")
                    self.assert_refused(f"error: {name}: invalid_header_or_row\n")

            small().write(self.csv)
            (self.csv / name).write_text("")
            self.assert_refused(f"error: {name}: invalid_header_or_row\n")
            (self.csv / name).write_text(",".join(names) + f"\n{SECRET}\n")
            self.assert_refused(f"error: {name}: invalid_header_or_row\n")
            (self.csv / name).write_bytes(b"\xff")
            self.assert_refused(f"error: {name}: invalid_text\n")

    def test_ac22_cells_that_are_not_written_that_way_are_refused(self) -> None:
        cases = (
            ("issues.csv", "p1,102,", "p1,0102,"), ("issues.csv", "p1,102,", "P1,102,"), ("issues.csv", ",true,", ",True,"),
            ("issues.csv", "2026-11-10T14:00:00Z", "2026-11-31T14:00:00Z"), ("issues.csv", ",board,", f",{SECRET},"),
            ("role_effort.csv", ",30,", ",30.0,"), ("role_effort.csv", ",30,", ",-30,"), ("role_effort.csv", ",30,", ",nan,"),
            ("role_effort.csv", ",30,", ",1e400,"), ("findings.csv", ",low,", ",Low,"),
            ("escaped_defects.csv", "2026-11-20T00:00:00Z", "2026-11-20"), ("invocations.csv", ",300,", f",{SECRET},"),
            ("invocations.csv", "2026-11-10T10:00:00.000Z", "2026-11-10T25:00:00.000Z"),
        )

        for name, old, new in cases:
            with self.subTest(file=name, new=new):
                self.replace_text(name, old, new)
                self.assertEqual(self.run_main(*self.argv()), 2)
                self.assertRegex(self.stderr, rf"^error: {re.escape(name)}: row \d+: invalid_value\n$")

    def test_ac23_repeated_keys(self) -> None:
        one, dev = issue(1), effort(1, "dev")
        qa = effort(1, "qa")
        self.refuse("issues.csv: row 2: duplicate_key", Extraction([one, one]))
        self.refuse("role_effort.csv: row 3: duplicate_key", Extraction([one], [dev, qa, dev]))
        self.refuse("findings.csv: row 2: duplicate_key", Extraction([one], [], [finding(1, 1), finding(1, 1, "qa")]))
        defect = escaped(1, None, "2026-11-20T00:00:00Z", "no_origin")
        self.refuse("escaped_defects.csv: row 2: duplicate_key", Extraction([one], defects=[defect, defect]))
        self.report(Extraction([one, issue(1, "p2")], [dev, effort(1, "dev", 2), effort(1, "dev", None)]))

    def test_ac23_rows_without_their_issue(self) -> None:
        opened = "2026-11-20T00:00:00Z"
        self.refuse("role_effort.csv: row 1: missing_issue", Extraction([issue(1)], [effort(2, "dev")]))
        self.refuse("findings.csv: row 1: missing_issue", Extraction([issue(1)], [], [finding(2, 1)]))
        self.refuse("escaped_defects.csv: row 1: missing_issue",
                    Extraction([issue(1)], defects=[escaped(2, None, opened, "no_origin")]))
        self.refuse("escaped_defects.csv: row 1: missing_issue", Extraction([issue(1)], defects=[escaped(1, 2, opened)]))
        self.refuse("invocations.csv: row 2: missing_issue", Extraction([issue(1)], runs=[invocation(1), invocation(2)]))
        self.report(Extraction([issue(1)], runs=[invocation(2, link="issue_not_loaded")]))

    def test_ac23_counts_and_links_that_do_not_match(self) -> None:
        opened = "2026-11-20T00:00:00Z"

        for column in ("findings", "test_bugs"):
            broken = Extraction([issue(1)], [], [bug(1, 1)])
            broken.rows["issues.csv"][0][column] = 2
            self.refuse("issues.csv: row 1: findings_mismatch", broken)

        self.refuse("issues.csv: row 1: findings_mismatch", Extraction([without_cycles(1)], [], [finding(1, 1)]))
        self.refuse("escaped_defects.csv: row 1: link_mismatch", Extraction([issue(1)], defects=[escaped(1, None, opened)]))
        self.refuse("escaped_defects.csv: row 1: link_mismatch",
                    Extraction([issue(1)], defects=[escaped(1, 1, opened, "no_origin")]))

    def test_the_runs_of_each_role_row_are_its_measured_invocations(self) -> None:
        """Files of two extractions do not match."""
        def given(roles: list, *runs: dict) -> Extraction:
            return Extraction([issue(1), issue(2)], roles, runs=runs, fills_runs=False)

        one = [effort(1, "dev")]
        wrong_role = "role_effort.csv: row 1: runs_mismatch"
        self.refuse(wrong_role, given(one))
        self.refuse(wrong_role, given(one, invocation(1), invocation(1)))
        self.refuse(wrong_role, given([not_run(1, "dev")], invocation(1, cycle=None)))

        for changed in ({"cycle": 2}, {"cycle": None}, {"role": "qa"}, {"phase": "estimation"}, {"issue_number": 2},
                        {"link": "issue_not_loaded"}):
            with self.subTest(changed=changed):
                self.refuse(wrong_role, given(one, invocation(1, **changed)))

        self.refuse(wrong_role, given([effort(1, "dev", runs=None)], invocation(1)))
        self.refuse("invocations.csv: row 2: runs_mismatch", given(one, invocation(1), invocation(2)))
        self.report(given([effort(1, "dev", runs=2), effort(1, "dev", None, records=0), estimation(1, "dev", 1),
                           effort(2, "qa", runs=0)],
                          invocation(1), invocation(1), invocation(1, cycle=None),
                          invocation(1, cycle=None, phase="estimation"), invocation(None)))
        self.report(given([effort(1, "dev", runs=None)], invocation(None)))

    def test_cells_that_the_extractor_fills_together(self) -> None:
        cases = (
            ("issues.csv", Extraction([issue(1, test_bugs=None)])),
            ("issues.csv", Extraction([issue(1, records_valid=None)])),
            ("issues.csv", Extraction([issue(1, first_to_homologation_source=None)])),
            ("role_effort.csv", Extraction([issue(1)], [effort(1, "dev", estimate_min=1)])),
            ("role_effort.csv", Extraction([issue(1)], [effort(1, "dev", active_min=None)])),
            ("role_effort.csv", Extraction([issue(1)], [effort(1, "dev", invocations=None)])),
            ("findings.csv", Extraction([issue(1)], [], [bug(1, 1, **{"class": None})])),
        )

        for name, extraction in cases:
            self.refuse(f"{name}: row 1: missing_value", extraction)

    def test_ac23_models_and_price_versions_of_the_table(self) -> None:
        one = issue(1)
        roles = [effort(1, "dev"), effort(1, "qa")]
        self.refuse("invocations.csv: row 1: unknown_model",
                    Extraction([one], roles, runs=[invocation(1, model_id="unlisted")]))
        self.refuse("invocations.csv: row 1: unknown_price_table_version",
                    Extraction([one], runs=[invocation(None, price_table_version="v0")]))
        self.report(Extraction([one], roles, runs=[invocation(1, model_id="other"),
                                                   invocation(1, "qa", model_id=None, models=2)]))

    def test_an_invalid_price_table_is_an_input_error(self) -> None:
        EMPTY.write(self.csv)

        with mock.patch.object(pm_dataset, "load_prices", side_effect=pm_dataset.PriceTableError(1, "x", SECRET)):
            self.assert_refused("error: price-table: invalid\n")

    def test_the_parser_is_the_one_of_previous(self) -> None:
        small().write(self.csv)
        self.assertEqual(len(pm_runs.load_previous(self.csv / "invocations.csv")), 5)


def without_cycles(number: int, **cells: object) -> dict:
    return issue(number, **dict.fromkeys(pm_dataset.QUALITY_CELLS), **cells)


class EmptyReportTests(ReportTestCase):
    def test_ac24_the_empty_report_is_complete(self) -> None:
        texts = self.report(EMPTY)
        self.assertEqual(self.stdout, "files: 2\nissues: 0\ncohort: 0\nmonths: 0\n")

        for language, report in texts.items():
            catalog = CATALOGS[language]

            for name, shown in catalog.items():
                if name.startswith(("heading_", "note_", "label_")):
                    self.assertIn(shown, report)

            tables = markdown_tables(report)
            captions = [line for line in report.splitlines() if line.startswith("**") and catalog["label_descriptive"] in line]
            self.assertEqual(len(captions), len(tables))
            self.assertIn(catalog["mark_small_n"], report)
            self.assertNotIn("None", report)

            for table in tables:
                for row in table[2:]:
                    self.assertTrue({"0", "n/a"} & set(row), row)

    def test_ac25_empty_cells_are_unknown_and_zeros_are_zeros(self) -> None:
        report = self.report(Extraction([issue(1, records_valid=0, records_rejected=2)], [effort(1, "qa", usd=None)]))["en"]
        self.assertIn("G-P5, valid record lines: 0% (0 of 2; N = 1). **Below 90%", report)
        self.assertIn("| 1 | 0 | 0% | 0 | 1 | 0 |", report)


class EndToEndTests(ExtractorTestCase):
    """The five files as the extractor writes them."""

    def test_an_extraction_becomes_a_report(self) -> None:
        plan = [line(rec="block", kind="planning", requested_by="po"), record_estimate("dev", 4), record_estimate("qa", 5)]
        cycle = [header(1), record("dev", 1, "complete"), record("qa", 1, "ready", run=3, blocked=1),
                 record_bug("F1", 1, "RC1"), resolution("F1", "applied"), transition("to_homologation", at("14:00"))]
        self.transcript("a1", said(at("10:30"), issue_line()), reply("m1", at("10:32")))
        self.transcript("a2", said(at("11:30"), issue_line()), reply("m2", at("11:34")), role="qa")
        issues = (record_issue(1, [comment(plan, at("09:00")), comment(cycle, at("15:00"), 2)],
                               [board("Doing", at("10:00")), board("To Homologation", at("14:00"))],
                               references=[reference(2)]),
                  defect(2, created="2026-01-20T00:00:00Z"))
        self.measure(*issues, config=self.tracked())
        argv = [sys.executable, str(EXTRACTOR_DIR / "pm_report.py"), "--input", str(self.out), "--out", str(self.out),
                "--month", "2026-01", "--as-of", "2026-03-03"]
        result = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        tables = markdown_tables((self.out / "report-2026-01.en.md").read_text(encoding="utf-8"))
        series = f"claude-opus-5-5 · claude-code · unknown · {PRICES} · 300"
        # 2 + 4 minutes over 4 + 5, and one escaped defect for one issue with one test bug.
        self.assertEqual(tables[0][2][:5], [series, "1", "1", "0.67", "n/a"])
        escapes = next(table for table in tables if "M1: escaped defects per issue [95%]" in table[0])
        self.assertEqual(escapes[2][1:7], ["1", "1.00", "100.0%", "0", "1", "1.00"])
        # Rows whose transcripts are gone still match, also without the records that gave their cycle.
        shutil.copy(self.out / "invocations.csv", self.tmp / "kept.csv")

        for kept in (issues, (record_issue(1, [], [board("To Homologation", at("14:00"))]),)):
            self.measure(*kept, projects=(), previous=self.tmp / "kept.csv")
            self.assertEqual(self.counted("previous_rows_kept"), 2)
            result = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
            self.assertEqual((result.returncode, result.stderr), (0, ""))

    def tracked(self) -> dict:
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["escaped_tracking_since"] = "2026-01-01"

        return config


class LanguageTests(ReportTestCase):
    def test_ac54_both_languages_have_the_same_structure_and_numbers(self) -> None:
        for name, extraction in (("empty", EMPTY), ("small", small()), ("full", full())):
            for as_of in ("2026-11-30", AS_OF):
                with self.subTest(fixture=name, as_of=as_of):
                    english, portuguese = self.report(extraction, as_of=as_of).values()
                    self.assertNotEqual(english, portuguese)
                    self.assert_same_tables(markdown_tables(english), markdown_tables(portuguese))
                    lines = [text.splitlines() for text in (english, portuguese)]
                    self.assertEqual(len(lines[0]), len(lines[1]))

                    for pair in zip(*lines):
                        self.assertEqual([re.match(r"#*", line).group() for line in pair][0],
                                         re.match(r"#*", pair[1]).group())

                        if not pair[0].startswith("|"):
                            self.assertEqual(*(sorted(numbers(line)) for line in pair))

    def assert_same_tables(self, english: list, portuguese: list) -> None:
        self.assertEqual(len(english), len(portuguese))

        for tables in zip(english, portuguese):
            self.assertEqual(*([len(row) for row in table] for table in tables))

            for rows in zip(*tables):
                for cells in zip(*rows):
                    self.assertEqual(*map(numbers, cells))

                    # A series, an alias and an issue number.
                    if " · " in cells[0] or re.fullmatch(r"p\d|#\d+", cells[0]):
                        self.assertEqual(cells[0], cells[1])

    def test_ac53_the_result_is_computed_once(self) -> None:
        EMPTY.write(self.csv)

        with mock.patch.object(pm_report, "build_document", wraps=pm_report.build_document) as build:
            self.assertEqual(self.run_main(*self.argv()), 0)

        build.assert_called_once()

    def test_ac54_the_catalogs_have_the_same_keys_and_placeholders(self) -> None:
        english, portuguese = CATALOGS.values()
        self.assertEqual(list(english), list(portuguese))
        self.assertTrue(all(text.strip() for catalog in CATALOGS.values() for text in catalog.values()))

        for name in english:
            fields = [sorted(field for _, field, _, _ in string.Formatter().parse(catalog[name]) if field is not None)
                      for catalog in CATALOGS.values()]
            self.assertEqual(*fields, name)
            self.assertEqual(*(sorted(numbers(catalog[name])) for catalog in CATALOGS.values()), name)

    def test_ac55_no_text_of_one_language_is_in_the_other(self) -> None:
        reports = self.report(full(), as_of="2026-11-30")

        for language, other in (LANGUAGES, LANGUAGES[::-1]):
            for name, shown in CATALOGS[other].items():
                if name in SHARED_TEXTS:
                    self.assertEqual(shown, CATALOGS[language][name])
                    continue

                with self.subTest(language=language, name=name):
                    self.assertNotEqual(shown, CATALOGS[language][name])

                    for part in re.split(r"\{[a-z_]+\}", shown):
                        if re.search(r"[^\W\d]{4}", part):
                            self.assertNotIn(part.strip(), reports[language])

    def test_every_text_is_used(self) -> None:
        sources = "".join(path.read_text(encoding="utf-8") for path in EXTRACTOR_DIR.glob("pm_*.py")
                          if not path.name.startswith("pm_catalog"))
        built = ("amount_", "col_n_", "col_share_", "col_time", "col_cost", "col_tokens", "col_m7_", "scope_")

        for name in CATALOGS["en"]:
            self.assertTrue(re.search(rf"[\"']{name}[\"']", sources) or name.startswith(built), name)

    def test_the_report_says_it_is_internal_and_not_about_people(self) -> None:
        for language, report in self.report(EMPTY).items():
            catalog = CATALOGS[language]
            self.assertIn(catalog["line_internal"], report.split("\n## ")[0])
            flow = report.split(catalog["heading_flow"])[1]
            self.assertTrue(flow.lstrip().startswith(catalog["note_people"]))
            self.assertEqual(report.count(catalog["note_people"]), 2)

        self.assertNotRegex(" ".join(CATALOGS["pt-BR"].values()), "(?i)tarefa")

    def test_ac55_the_fixed_labels(self) -> None:
        reports = self.report(full(), as_of="2026-11-30")

        for text in ("descriptive, no control group", "N < 20: descriptive only", "API-equivalent USD",
                     "immature until 2026-12-31"):
            self.assertIn(text, reports["en"])

        for text in ("descritivo, sem grupo de controle", "N < 20: só descritivo", "USD equivalente de API",
                     "imaturo até 2026-12-31"):
            self.assertIn(text, reports["pt-BR"])

        # A decimal point in both: no comma between digits.
        self.assertNotRegex(reports["pt-BR"], r"\d,\d")

    def test_ac17_a_seed_changes_only_the_intervals_and_itself(self) -> None:
        extraction = full()
        first = self.report(extraction)
        self.assertEqual(self.report(extraction, "--seed", "84"), first)
        second = self.report(extraction, "--seed", "7")

        for language in LANGUAGES:
            self.assertNotEqual(first[language], second[language])
            self.assertEqual(*(re.sub(r"\[-?[\d.%]+; [\d.%]+\]", "[]", text).replace(f" {seed}, B", "", 1)
                               for text, seed in ((first[language], 84), (second[language], 7))))


class DocumentationTests(unittest.TestCase):
    def read(self, rel: str) -> str:
        return (REPO_ROOT / rel).read_text(encoding="utf-8")

    def test_ac56_the_report_is_documented(self) -> None:
        doc = self.read("docs/process-metrics.md")

        for text in ("## Monthly report", 'pm_report.py" --input', "--as-of", "--seed", "`report-YYYY-MM.en.md`",
                     "`report-YYYY-MM.pt-BR.md`", "as_of_before_data"):
            self.assertIn(text, doc)

        deleting = doc.split("## Deleting records")[1].split("\n## ")[0]
        for text in ("report-YYYY-MM", "of any month", "leaves the earlier reports in place"):
            self.assertIn(text, deleting)

        for text in ("`runs_mismatch`", "#105", "one identifiable issue", "any one client", "not valid for evaluating people"):
            self.assertIn(text, doc)

        self.assertIn("csvio, reconcile, stats", self.read("benchmark/README.md"))

        for name in ("not_tracked", "planned_not_run", "zero_ratio", "executions_without_record", "open_issues",
                     "invocations_unpriced", "invocations_incomplete", "comments_malformed", "comments_edited",
                     "blocks_conflict"):
            self.assertIn(f"`{name}`", doc)

    def test_ac57_the_decision_and_the_layout_name_the_new_code(self) -> None:
        adr = self.read("docs/decisions/0007-shared-measurement-code.md")
        self.assertIn("## Amendment: descriptive statistics (#84)", adr)
        self.assertIn("stats.py", adr)
        self.assertIn("monthly report", self.read("docs/development.md"))
        self.assertIn("process-metrics/pm_report.py", self.read("CHANGELOG.md").split("## 0.2.0", 1)[0])


if __name__ == "__main__":
    unittest.main()

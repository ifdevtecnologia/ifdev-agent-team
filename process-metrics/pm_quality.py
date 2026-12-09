"""What QA catches and what escapes, the findings of the reviewers and the guardrails beside them (issue #84)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from pm_cohort import (
    ESCAPE_WINDOW,
    ORIGINS,
    REVIEWER,
    SPECIALIZED,
    Series,
    cohort_of,
    grouped,
    has_recorded,
    is_consecutive,
    is_mature,
    is_reviewed,
    issue_series,
    matures_on,
    moment,
    month_of,
    per_role,
    tally,
    without_record,
)
from pm_dataset import Dataset, IssueData, Key, Row, total
from pm_document import (
    COUNT,
    PERCENT,
    RATIO,
    Block,
    Cell,
    Context,
    Estimate,
    Heading,
    Line,
    Number,
    Raw,
    Table,
    Text,
    WithInterval,
    counters,
    marks,
    series_cell,
)
from pm_reader import APPLIED
from pm_records import FINDING_ROLES, QA, REVIEWER_ROLES, VOCABULARIES
from pm_runs import LINKED
from pm_shared import median, ratio_of_sums
from pm_tables import AMBIGUOUS_ORIGIN, BEFORE_HOMOLOGATION, NO_ORIGIN

# The share of valid record lines below which the declared metrics of a month are marked as incomplete: 9/10.
COVERAGE_PART, COVERAGE_WHOLE = 9, 10
DECIDED = (APPLIED, "rejected", "deferred")
DEFECT, IMPROVEMENT = "defect", "improvement"
QA_STATUSES = ("no_cycle_block", "qa_applicable", "qa_not_recorded", "without_qa")
QA_APPLICABLE = QA_STATUSES[1]
COUNTED = "counted"
DEFECT_REASONS = (NO_ORIGIN, AMBIGUOUS_ORIGIN, BEFORE_HOMOLOGATION, "origin_outside_cohort", "origin_without_qa",
                  "origin_not_exported", "origin_not_tracked", "after_window", COUNTED)
TOTAL = "all"
GP1 = "mark_gp1"
INCOMPLETE = "mark_incomplete"

# The ratio of sums of one issue: numerator and denominator.
Pair = tuple[float, float]


def qa_status(issue: IssueData) -> str:
    if issue.row["cycles"] is None:
        return "no_cycle_block"

    if has_recorded(issue, (QA,)):
        return QA_APPLICABLE

    is_measured = any(row["role"] == QA and row["invocations_transcript"] for row in issue.role_rows())

    return "qa_not_recorded" if is_measured else "without_qa"


def with_cycles(cohort: Iterable[IssueData]) -> list[IssueData]:
    """The issues whose quality is known."""
    return [issue for issue in cohort if issue.row["cycles"] is not None]


def with_qa(cohort: Iterable[IssueData]) -> list[IssueData]:
    return [issue for issue in cohort if qa_status(issue) == QA_APPLICABLE]


def quality_series(issue: IssueData) -> Series:
    return issue_series(issue).without_prices


def record_lines(cohort: Iterable[IssueData]) -> tuple[int, int]:
    """G-P5: the valid record lines and all of them."""
    valid = rejected = 0

    for issue in cohort:
        valid += issue.row["records_valid"]
        rejected += issue.row["records_rejected"]

    return valid, valid + rejected


def incomplete_mark(cohort: Iterable[IssueData]) -> str | None:
    """Below 90% of valid lines, the metrics that agents declare are marked."""
    valid, lines = record_lines(cohort)

    return INCOMPLETE if valid * COVERAGE_WHOLE < lines * COVERAGE_PART else None


# M1 and M4


def is_tracked(issue: IssueData) -> bool:
    return issue.row["escaped_tracked"] is True


def origin_reason(defect: Row, origins: dict[Key, IssueData]) -> str:
    """Whether a linked defect counts in M1; <origins> are the issues of the cohort."""
    origin = origins.get((defect["repo_alias"], defect["origin_issue_number"]))

    if origin is None:
        return "origin_outside_cohort"

    if qa_status(origin) != QA_APPLICABLE:
        return "origin_without_qa"

    if origin.row["escaped_tracked"] is None:
        return "origin_not_exported"

    if not is_tracked(origin):
        return "origin_not_tracked"

    homologated_at, opened_at = moment(origin.row["first_to_homologation_at"]), moment(defect["opened_at"])

    if opened_at < homologated_at:
        return BEFORE_HOMOLOGATION

    return COUNTED if opened_at <= homologated_at + ESCAPE_WINDOW else "after_window"


@dataclass(frozen=True)
class EscapeRow:
    """M1 and M4 of one series, which never appear apart."""

    series: Series
    m4: Estimate
    m4b: Estimate
    recurrences: int
    m1: Estimate

    @property
    def n(self) -> int:
        return self.m4.n


def _per_issue(column: str) -> Callable[[IssueData], Pair]:
    return lambda issue: (issue.row[column], 1)


def _estimate(
    context: Context, metric: str, series: Series, issues: Sequence[IssueData], pair: Callable[[IssueData], Pair]
) -> Estimate:
    return context.estimate(metric, series, [pair(issue) for issue in issues], ratio_of_sums)


def escape_rows(context: Context, dataset: Dataset, cohort: Sequence[IssueData]) -> list[EscapeRow]:
    origins = {issue.key: issue for issue in cohort}
    escaped = Counter((defect["repo_alias"], defect["origin_issue_number"]) for defect in dataset.escaped
                      if defect["link"] == LINKED and origin_reason(defect, origins) == COUNTED)
    rows = []

    for series, issues in grouped(with_qa(cohort), quality_series):
        tracked = [issue for issue in issues if is_tracked(issue)]
        rows.append(EscapeRow(
            series,
            _estimate(context, "M4", series, issues, _per_issue("test_bugs")),
            _estimate(context, "M4b", series, issues, lambda issue: (issue.row["test_bugs"] > 0, 1)),
            sum(issue.row["recurrences"] for issue in issues),
            _estimate(context, "M1", series, tracked, lambda issue: (escaped[issue.key], 1)),
        ))

    return rows


def escape_counts(dataset: Dataset, cohort: Sequence[IssueData], month: str) -> list[tuple[str, int]]:
    """Why issues are not in the population of M1 and why defects are not in its numerator. A defect without an
    origin belongs to no month, so it counts in the one it was opened in."""
    qa = with_qa(cohort)
    origins = {issue.key: issue for issue in cohort}
    reasons = [
        origin_reason(defect, origins) if defect["link"] == LINKED else defect["link"]
        for defect in dataset.escaped if defect["link"] == LINKED or month_of(defect["opened_at"]) == month
    ]

    return [
        *tally(QA_STATUSES, map(qa_status, cohort)),
        ("not_exported", sum(issue.row["escaped_tracked"] is None for issue in qa)),
        ("not_tracked", sum(issue.row["escaped_tracked"] is False for issue in qa)),
        *tally(DEFECT_REASONS, reasons),
    ]


# Trend and G-P1


@dataclass(frozen=True)
class MonthQuality:
    month: str
    rows: tuple[EscapeRow, ...]
    mark: str | None


def worse_series(earlier: Sequence[EscapeRow], later: Sequence[EscapeRow]) -> set[Series]:
    """G-P1: the series where fewer bugs were found in testing and more escaped."""
    before = {row.series: row for row in earlier}
    found = set()

    for row in later:
        past = before.get(row.series)

        if past is None or None in (past.m4.value, row.m4.value, past.m1.value, row.m1.value):
            continue

        if row.m4.value < past.m4.value and row.m1.value > past.m1.value:
            found.add(row.series)

    return found


def month_quality(seed: int, dataset: Dataset, months: Iterable[str]) -> list[MonthQuality]:
    found = []

    for month in months:
        cohort = cohort_of(dataset, month)
        rows = escape_rows(Context(seed, month), dataset, cohort)
        found.append(MonthQuality(month, tuple(rows), incomplete_mark(cohort)))

    return found


def warnings(qualities: Sequence[MonthQuality], as_of: str) -> set[tuple[str, Series]]:
    """The (month, series) with the G-P1 warning: both months mature and consecutive."""
    return {
        (later.month, series)
        for earlier, later in zip(qualities, qualities[1:])
        if is_consecutive(earlier.month, later.month) and is_mature(later.month, as_of)
        for series in worse_series(earlier.rows, later.rows)
    }


# Cells of M1 and M4


ESCAPE_COLUMNS = ("col_series", "col_n_m4", "col_m4", "col_m4b", "col_recurrences", "col_n_m1", "col_m1", "col_mark")


def escape_cells(row: EscapeRow, *others: str | None) -> tuple[Cell, ...]:
    """M1 is never zero for issues whose escapes nobody was labelling."""
    m1: Cell = Text("not_tracked") if row.n and not row.m1.n else WithInterval(row.m1, RATIO)

    return (
        series_cell(row.series),
        Number(row.n),
        WithInterval(row.m4, RATIO),
        WithInterval(row.m4b, PERCENT),
        Number(row.recurrences if row.n else None),
        Number(row.m1.n),
        m1,
        marks(min(row.n, row.m1.n), *others),
    )


# Findings


def _recorded(issue: IssueData, findings: Iterable[Row]) -> list[Row]:
    """The findings of the roles that recorded an invocation in the issue."""
    return [finding for finding in findings if has_recorded(issue, (finding["role"],))]


def _scope_cell(scope: str) -> Cell:
    """A role, whose name is the same in every language, or a group of roles."""
    return Text(f"scope_{scope}") if scope in (TOTAL, SPECIALIZED) else Raw(scope)


def _origin_cell(origin: str) -> Cell:
    """An origin of findings: the `reviewer` origin also holds the `dev-reviewer` (decision record 0011), so it is a
    group, like the specialized reviewers."""
    return Text("scope_reviewer_origin") if origin == REVIEWER else _scope_cell(origin)


def _findings(issue: IssueData, roles: Iterable[str]) -> list[Row]:
    return [finding for finding in issue.findings if finding["role"] in roles]


def _root_causes(issue: IssueData) -> dict[str, list[Row]]:
    """The findings of each root cause, the earliest first."""
    found: dict[str, list[Row]] = {}

    for finding in sorted(issue.findings, key=lambda row: (row["cycle"], int(row["finding_id"][1:]))):
        if finding["test_bug"]:
            found.setdefault(finding["root_cause_key"], []).append(finding)

    return found


def bug_classes(issue: IssueData) -> list[str]:
    """The class of each root cause: the one of its earliest finding."""
    return [causes[0]["class"] for causes in _root_causes(issue).values()]


def _class_table(context: Context, cohort: Sequence[IssueData], mark: str | None) -> Table:
    rows = []

    for series, issues in grouped(with_qa(cohort), quality_series):
        classes = [bug_classes(issue) for issue in issues]

        for name in VOCABULARIES["class"]:
            pairs = [(found.count(name), len(found)) for found in classes]
            share = context.estimate(f"M5.class.{name}", series, pairs, ratio_of_sums)
            rows.append((Raw(f"`{name}`"), series_cell(series), Number(len(issues)),
                         Number(sum(part for part, _ in pairs) if issues else None),
                         WithInterval(share, PERCENT), marks(len(issues), mark)))

    return Table("table_m5", ("col_class", "col_series", "col_n", "col_root_causes", "col_share", "col_mark"), tuple(rows))


def _improvements(issue: IssueData, roles: Iterable[str]) -> list[Row]:
    return [finding for finding in _findings(issue, roles) if finding["kind"] == IMPROVEMENT]


def _applied(findings: Iterable[Row]) -> int:
    return sum(finding["resolution"] == APPLIED for finding in findings)


def _m6_table(context: Context, cohort: Sequence[IssueData], mark: str | None) -> Table:
    rows = []

    for origin, roles in ORIGINS.items():
        reviewed = [issue for issue in with_cycles(cohort) if has_recorded(issue, roles)]

        for series, issues in grouped(reviewed, quality_series):
            found = {issue.key: _improvements(issue, roles) for issue in issues}
            applied = _estimate(context, f"M6.origin.{origin}", series, issues,
                                lambda issue, found=found: (_applied(found[issue.key]), 1))
            raised = _estimate(context, f"M6_raised.origin.{origin}", series, issues,
                               lambda issue, found=found: (len(found[issue.key]), 1))
            rows.append((_origin_cell(origin), series_cell(series), Number(applied.n), WithInterval(applied, RATIO),
                         WithInterval(raised, RATIO), marks(applied.n, mark)))

    return Table("table_m6", ("col_origin", "col_series", "col_n", "col_m6", "col_m6_raised", "col_mark"), tuple(rows))


@dataclass(frozen=True)
class _Decisions:
    """A share of decided findings: which ones it looks at and which ones it counts."""

    metric: str
    roles: tuple[str, ...]
    find: Callable[[IssueData, Iterable[str]], list[Row]]
    is_counted: Callable[[Row], bool]
    columns: tuple[str, str]

    def pair(self, findings: Sequence[Row]) -> Pair:
        decided = [finding for finding in findings if finding["resolution"] in DECIDED]

        return sum(map(self.is_counted, decided)), len(decided)


M6B = _Decisions("M6b", FINDING_ROLES, _improvements, lambda finding: finding["resolution"] == APPLIED,
                 ("col_applied", "col_m6b"))
GP4 = _Decisions("G-P4", REVIEWER_ROLES, _findings,
                 lambda finding: finding["resolution"] == "rejected" and finding["reason"] == "wrong",
                 ("col_wrong", "col_gp4"))


def _decision_row(
    context: Context, kind: _Decisions, scope: str, series: Series, found: Sequence[Sequence[Row]], mark: str | None
) -> tuple[Cell, ...]:
    pairs = [kind.pair(findings) for findings in found]
    counted, decided = (sum(numbers) for numbers in zip(*pairs)) if pairs else (None, None)
    undecided = sum(map(len, found)) - decided if pairs else None
    share = context.estimate(f"{kind.metric}.role.{scope}", series, pairs, ratio_of_sums)

    return (_scope_cell(scope), series_cell(series), Number(len(found)), Number(counted), Number(decided), Number(undecided),
            WithInterval(share, PERCENT), marks(len(found), mark))


def _decision_table(
    context: Context, kind: _Decisions, caption: str, cohort: Sequence[IssueData], mark: str | None
) -> Table:
    """In total and per role that recorded an invocation."""
    rows = []

    for scope, roles in ((TOTAL, kind.roles), *((role, (role,)) for role in kind.roles)):
        issues = [issue for issue in with_cycles(cohort) if has_recorded(issue, roles)]

        if issues or scope == TOTAL:
            rows += [
                _decision_row(context, kind, scope, series, [_recorded(issue, kind.find(issue, roles)) for issue in found], mark)
                for series, found in grouped(issues, quality_series)
            ]

    counted, share = kind.columns
    columns = ("col_role", "col_series", "col_n", counted, "col_decided", "col_undecided", share, "col_mark")

    return Table(caption, columns, tuple(rows))


def _defects(issue: IssueData, roles: Iterable[str], severities: Iterable[str]) -> Pair:
    """The defects of some reviewers, over one issue."""
    found = _findings(issue, roles)

    return sum(finding["kind"] == DEFECT and finding["severity"] in severities for finding in found), 1


def _m7_table(context: Context, cohort: Sequence[IssueData], mark: str | None) -> Table:
    """Every row is over all reviewed issues, so the roles add up to the total."""
    severities = VOCABULARIES["severity"]
    scopes = ((TOTAL, severities), *((severity, (severity,)) for severity in severities))
    reviewed = [issue for issue in with_cycles(cohort) if is_reviewed(issue)]
    raised = {finding["role"] for issue in reviewed for finding in issue.findings if finding["kind"] == DEFECT}
    shown = [role for role in REVIEWER_ROLES if role in raised or any(has_recorded(issue, (role,)) for issue in reviewed)]
    rows = []

    for role in (TOTAL, *shown):
        roles = REVIEWER_ROLES if role == TOTAL else (role,)

        for series, issues in grouped(reviewed, quality_series):
            cells = [
                WithInterval(_estimate(context, f"M7.role.{role}.{scope}", series, issues,
                                       lambda issue, roles=roles, mine=mine: _defects(issue, roles, mine)), RATIO)
                for scope, mine in (*scopes[1:], scopes[0])
            ]
            rows.append((_scope_cell(role), series_cell(series), Number(len(issues)), *cells, marks(len(issues), mark)))

    columns = ("col_role", "col_series", "col_n", *(f"col_m7_{severity}" for severity in severities), "col_m7_total",
               "col_mark")

    return Table("table_m7", columns, tuple(rows))


def _m9_table(context: Context, cohort: Sequence[IssueData], mark: str | None) -> Table:
    rows = []

    for series, issues in grouped(with_cycles(cohort), quality_series):
        returns = [issue.row["cycles"] - 1 for issue in issues]
        cells = (
            context.estimate("M9", series, [(value, 1) for value in returns], ratio_of_sums),
            context.estimate("M9.median", series, returns, median),
            context.estimate("M9.share", series, [(value > 0, 1) for value in returns], ratio_of_sums),
        )
        rows.append((series_cell(series), Number(len(issues)),
                     *(WithInterval(cell, kind) for cell, kind in zip(cells, (RATIO, RATIO, PERCENT))),
                     marks(len(issues), mark)))

    return Table("table_m9", ("col_series", "col_n", "col_m9", "col_m9_median", "col_m9_share", "col_mark"), tuple(rows))


def checks(issue: IssueData, roles: Iterable[str] | None) -> Pair:
    """(blocked, run) of the recorded invocations of some roles, or of all."""
    rows = [row for row in issue.role_rows() if roles is None or row["role"] in roles]

    return total(rows, "checks_blocked"), total(rows, "checks_run")


def _gp3_table(context: Context, cohort: Sequence[IssueData], mark: str | None) -> Table:
    rows = []

    for scope, roles, population in ((QA, (QA,), with_qa(cohort)), (TOTAL, None, with_cycles(cohort))):
        for series, issues in grouped(population, quality_series):
            found = [checks(issue, roles) for issue in issues]
            blocked = context.estimate(f"G-P3.role.{scope}", series, [(part, 1) for part, _ in found], ratio_of_sums)
            share = context.estimate(f"G-P3.share.role.{scope}", series, [(part, part + ran) for part, ran in found],
                                     ratio_of_sums)
            rows.append((_scope_cell(scope), series_cell(series), Number(len(issues)), WithInterval(blocked, RATIO),
                         WithInterval(share, PERCENT), marks(len(issues), mark)))

    return Table("table_gp3", ("col_role", "col_series", "col_n", "col_gp3", "col_gp3_share", "col_mark"), tuple(rows))


def _finding_counts(cohort: Sequence[IssueData]) -> list[tuple[str, int]]:
    conflicts = [causes for issue in with_qa(cohort) for causes in _root_causes(issue).values()
                 if len({cause["class"] for cause in causes}) > 1]
    qa_defects = [finding for issue in cohort for finding in _findings(issue, (QA,)) if finding["kind"] == DEFECT]

    return [
        ("findings_without_invocation", sum(len(issue.findings) - len(_recorded(issue, issue.findings)) for issue in cohort)),
        ("class_conflict", len(conflicts)),
        ("qa_other_defects", sum(not finding["test_bug"] for finding in qa_defects)),
    ]


# Records


RECORD_COUNTERS = ("comments_malformed", "comments_edited", "blocks_conflict")


def record_counts(cohort: Sequence[IssueData]) -> list[tuple[str, int]]:
    unrecorded = sum(max(0, without_record(rows)) for issue in cohort for rows in per_role(issue).values())

    return [
        *((name, sum(issue.row[name] for issue in cohort)) for name in RECORD_COUNTERS),
        ("executions_without_record", unrecorded),
    ]


def gp5_line(cohort: Sequence[IssueData]) -> Line:
    valid, lines = record_lines(cohort)
    mark = incomplete_mark(cohort)

    return Line("line_gp5" if mark is None else "line_gp5_incomplete", {
        "share": Number(valid / lines if lines else None, PERCENT), "valid": Number(valid, COUNT),
        "lines": Number(lines, COUNT), "n": Number(len(cohort), COUNT),
    })


# Blocks


def quality_blocks(
    context: Context, dataset: Dataset, cohort: Sequence[IssueData], rows: Sequence[EscapeRow], warned: set, as_of: str
) -> list[Block]:
    mark = incomplete_mark(cohort)
    caption = "table_escapes" if is_mature(context.month, as_of) else "table_escapes_immature"
    escapes = tuple(
        escape_cells(row, GP1 if (context.month, row.series) in warned else None, mark) for row in rows)

    return [
        Heading("heading_quality"),
        Table(caption, ESCAPE_COLUMNS, escapes, {"date": matures_on(context.month).isoformat()}),
        Line("note_m1"),
        counters("table_escape_counters", escape_counts(dataset, cohort, context.month)),
        _gp3_table(context, cohort, mark),
        _class_table(context, cohort, mark),
        _m6_table(context, cohort, mark),
        _decision_table(context, M6B, "table_m6b", cohort, mark),
        _m7_table(context, cohort, mark),
        _decision_table(context, GP4, "table_gp4", cohort, mark),
        counters("table_finding_counters", _finding_counts(cohort)),
        _m9_table(context, cohort, mark),
        gp5_line(cohort),
        counters("table_record_counters", record_counts(cohort)),
    ]

"""The English texts of the monthly report (issue #84), with the same keys and placeholders as the Portuguese ones."""

from __future__ import annotations

CATALOG = {
    "label_descriptive": "descriptive, no control group",
    "label_line": "This report is **descriptive, no control group**.",
    "mark_small_n": "N < 20: descriptive only",
    "mark_axes_n": "axes with different N",
    "mark_gp1": "G-P1: M4 fell and M1 rose since the month before",
    "mark_incomplete": "incomplete: G-P5 below 90%",
    "not_tracked": "n/a (not tracked)",
    "title": "Process metrics report: {month} (internal)",
    "line_period": "Month {month} (UTC), data as of {as_of}.",
    "line_in_progress": "**Month in progress (`in_progress`):** its numbers will still change.",
    "line_immature": "**M1 is immature until {date}:** escaped defects may still appear.",
    "line_cohort": "Issues in the month: N = {n}.",
    "line_seed": "Intervals: 95% percentile bootstrap over issues, seed {seed}, B = {resamples}.",
    "line_gp5": "G-P5, valid record lines: {share} ({valid} of {lines}; N = {n}).",
    "line_gp5_incomplete": (
        "G-P5, valid record lines: {share} ({valid} of {lines}; N = {n}). **Below 90%: the declared metrics "
        "of the month are incomplete.**"
    ),
    "note_unit": (
        "The unit is the issue, in the month (UTC) of its first entry to To Homologation, with all its work, "
        "whatever its dates. Invocations and findings are never the N."
    ),
    "note_not_measured": (
        "Not measured: the main agent and Codex. An empty or unknown value is `n/a`; a true zero is `0`."
    ),
    "note_statistics": (
        "Quartiles need N >= 4 and intervals N >= 5; below N = 20 the interval covers less than it says and "
        "is coarse for a median, and [v; v] is not certainty. Intervals are not adjusted for multiple rows, "
        "and their overlap is not a test."
    ),
    "note_series": (
        "Series: model · tool · toolkit · price table · idle cap (s). Different series are never pooled. A "
        "component with + mixes values: extracting again with one price version and idle cap fixes that only "
        "while the transcripts exist. Findings and lead times do not depend on prices or on the cap, so they "
        "show `n/a` there."
    ),
    "note_toolkit": (
        "`unknown` in a series is the toolkit version: `toolkit_sha` is not recorded yet, so a change of the "
        "toolkit does not break the series."
    ),
    "note_usd": "Costs are in API-equivalent USD, not what a subscription charges.",
    "heading_efficiencies": "Efficiencies",
    "heading_effort": "Effort per role",
    "heading_planning": "Planning cost",
    "heading_quality": "Quality",
    "heading_flow": "Flow",
    "heading_trend": "Trend",
    "heading_coverage": "Coverage and exclusions",
    "heading_limitations": "Limitations",
    "col_series": "Series",
    "col_n": "N",
    "col_mark": "Mark",
    "col_role": "Role",
    "col_median": "Median [95%]",
    "col_quartiles": "P25–P75",
    "col_counter": "Counter",
    "col_count": "Count",
    "col_axis": "Axis",
    "col_month": "Month",
    "col_project": "Project",
    "col_issue": "Issue",
    "col_status": "Status",
    "col_amount": "Amount",
    "col_sum": "Sum",
    "col_share": "Share [95%]",
    "col_time": "Time",
    "col_cost": "Cost",
    "col_tokens": "Tokens",
    "col_n_active_min": "Minutes: N",
    "col_share_active_min": "Minutes: share [95%]",
    "col_n_cost_usd_eq": "API-equivalent USD: N",
    "col_share_cost_usd_eq": "API-equivalent USD: share [95%]",
    "col_n_tokens_total": "Total tokens: N",
    "col_share_tokens_total": "Total tokens: share [95%]",
    "col_planning_median": "Planning: median [95%]",
    "col_planning_quartiles": "Planning: P25–P75",
    "col_planning_share": "Share of the issue: median [95%]",
    "col_planning_share_quartiles": "Share of the issue: P25–P75",
    "col_planning_month": "Share of the month [95%]",
    "col_n_m4": "N (M4)",
    "col_m4": "M4: bugs found in testing per issue [95%]",
    "col_m4b": "M4b: issues with a bug [95%]",
    "col_recurrences": "Recurrences",
    "col_n_m1": "N (M1)",
    "col_m1": "M1: escaped defects per issue [95%]",
    "col_gp3": "G-P3: blocked checks per issue [95%]",
    "col_gp3_share": "G-P3: blocked share of checks [95%]",
    "col_class": "Bug class",
    "col_root_causes": "Root causes",
    "col_origin": "Origin",
    "col_m6": "M6: applied per issue [95%]",
    "col_m6_raised": "M6: raised per issue [95%]",
    "col_applied": "Applied",
    "col_wrong": "Wrong",
    "col_decided": "Decided",
    "col_undecided": "`undecided`",
    "col_m6b": "M6b: applied of decided [95%]",
    "col_gp4": "G-P4: wrong of decided [95%]",
    "col_m7_critical": "M7 critical [95%]",
    "col_m7_high": "M7 high [95%]",
    "col_m7_medium": "M7 medium [95%]",
    "col_m7_low": "M7 low [95%]",
    "col_m7_total": "M7 all severities [95%]",
    "col_m9": "M9: returns per issue [95%]",
    "col_m9_median": "M9: median [95%]",
    "col_m9_share": "M9: issues with rework [95%]",
    "col_time_n": "Time: N",
    "col_time_median": "Time: median [95%]",
    "col_time_quartiles": "Time: P25–P75",
    "col_time_geometric": "Time: geometric mean",
    "col_time_within": "Time: in [0.5; 2]",
    "col_cost_n": "Cost: N",
    "col_cost_median": "Cost: median [95%]",
    "col_cost_quartiles": "Cost: P25–P75",
    "col_cost_geometric": "Cost: geometric mean",
    "col_cost_within": "Cost: in [0.5; 2]",
    "col_tokens_n": "Tokens: N",
    "col_tokens_median": "Tokens: median [95%]",
    "col_tokens_quartiles": "Tokens: P25–P75",
    "col_tokens_geometric": "Tokens: geometric mean",
    "col_tokens_within": "Tokens: in [0.5; 2]",
    "amount_active_min": "Active minutes",
    "amount_cost_usd_eq": "API-equivalent USD",
    "amount_tokens_total": "Total tokens",
    "amount_tokens_input": "Input tokens",
    "amount_tokens_output": "Output tokens",
    "amount_tokens_cache_creation": "Cache creation tokens",
    "amount_tokens_cache_read": "Cache read tokens",
    "amount_invocations_transcript": "Measured invocations",
    "scope_all": "all roles",
    "scope_specialized": "specialized reviewers",
    "scope_reviewer_origin": "reviewer and dev-reviewer",
    "table_eff_issue": "Efficiency per issue: actual over estimate, 1 = as estimated",
    "table_eff_role": "Efficiency per role: actual over estimate, 1 = as estimated",
    "table_eff_by_main": "Dev work by the main agent (declared time), outside the rows above",
    "table_eff_funnel": "Population of the efficiencies: each issue of the month once",
    "table_eff_exclusions": "Inside the eligible issues, and roles on only one side",
    "table_eff_issues": "Issues of the month",
    "table_rework": "Rework: share of the actuals after cycle 1, of the issues with an efficiency",
    "table_effort_shares": "Share of the measured effort, of the issues measured completely",
    "table_effort_amounts": "Effort per role and issue, of the issues measured completely",
    "table_gp2": "G-P2: API-equivalent USD per issue",
    "table_effort_counters": "Issues measured completely, or the first reason why not",
    "table_planning": "Cost of the estimation step, and its share of estimation plus execution",
    "table_planning_counters": "Planned issues whose estimation step was measured",
    "table_escapes": "M1 and M4",
    "table_escapes_immature": "M1 and M4, immature until {date}",
    "table_escape_counters": "Population of M1 and M4, and defects outside M1",
    "table_gp3": "G-P3: checks that could not run, of QA and of all roles",
    "table_m5": "M5: root causes of test bugs per class",
    "table_m6": "M6: improvements per reviewed issue",
    "table_m6b": "M6b: improvements applied, of the decided ones",
    "table_m7": "M7: defects raised by reviewers, per reviewed issue; N is all reviewed issues, in every row",
    "table_gp4": "G-P4: findings of reviewers rejected as wrong, of the decided ones",
    "table_finding_counters": "Findings to read with care: outside M6b and G-P4, and possibly inside M6 and M7",
    "table_m9": "M9: returns to Doing with a published cycle",
    "table_record_counters": "Records",
    "table_lead": "Lead time (hours): from Doing to the first To Homologation",
    "table_approval": "Approval wait (minutes), a lower bound: manual tool approvals inside subagents",
    "table_outside": "Outside subagents (hours): human time, queue and main agent, not told apart",
    "table_flow_counters": "Issues with a lead time, or why not",
    "table_trend_eff": "Efficiency medians per month, block {block}",
    "table_trend_escapes": "M1 and M4 of the mature months, block {block}",
    "table_cohort": "Every issue of the files, by the first reason that applies",
    "table_measurement": "Issues and invocations of the month",
    "table_links": "Measured invocations of the files, by link",
    "line_effort_by_main": (
        "Dev work by the main agent: {minutes} declared minutes (N = {issues}), never added to the tables."
    ),
    "note_eff_cost_bias": (
        "`eff_cost` may be biased upward: cache reads are in the actual cost and maybe not in the estimate."
    ),
    "note_eff_local_order": (
        "A local planning block has no trustworthy time, so whether it came before Doing cannot be checked: "
        "`order_not_checkable`."
    ),
    "note_effort": (
        "Share of the measured subagent effort: the main agent and Codex are not measured. Minutes are "
        "effort, and parallel roles overlap."
    ),
    "note_planning": (
        "Planning is the estimation runs only. Repeated rounds count, and the estimate of the main agent has "
        "no transcript."
    ),
    "note_m1": (
        "M1 counts labelled defects opened up to 30 days after the first To Homologation, in the month of "
        "the issue they escaped from; zero means that none was labelled. A defect without a known origin "
        "counts here in the month it was opened. Skipping QA lowers M4: see `without_qa`."
    ),
    "note_trend": (
        "Months up to the one of this report, with at least one issue. Each block is one series without "
        "another in between; blocks are not connected. M1 and M4 appear for mature months only."
    ),
    "note_no_control": "No control group: nothing here says that the toolkit causes a result.",
    "note_declared": "Findings, verdicts and checks are declared by the same agents that did the work.",
    "note_selection": "Whoever runs the instrument chooses which issues use it and which are skipped.",
    "note_labelling": "Escaped defects are labelled by hand, so M1 is as complete as the labels.",
    "note_skipped": "Skipped issues (`skip_issues`) have no row in the files and are invisible here.",
    "note_people": (
        "This report is not meant for evaluating people and is not valid for that. With one developer, the "
        "approval wait and the lead time are about that person."
    ),
    "note_pseudonymous": "Aliases and issue numbers are pseudonymous, not anonymous.",
    "line_internal": "**Internal: do not publish or share it.** There is no public mode yet.",
}

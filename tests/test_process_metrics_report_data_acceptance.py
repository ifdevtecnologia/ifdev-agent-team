"""QA acceptance tests of the extractor data of the monthly report (issue #104): the command as the owner runs it, in
its own process, and the documented commands with a fake `gh`. Each test is named after the criterion it proves."""

from __future__ import annotations

import copy
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from process_metrics_support import (
    CONFIG,
    EXTRACTOR_DIR,
    LOGIN,
    REPO,
    REPO_ROOT,
    ExtractorTestCase,
    at,
    board,
    comment,
    defect,
    delivered,
    escaped,
    estimate,
    header,
    invocation,
    issue,
    issue_line,
    json_lines,
    label,
    page,
    planning,
    reference,
    reply,
    said,
    transition,
)

SCRIPT = EXTRACTOR_DIR / "pm_extract.py"
FILES = ["escaped_defects.csv", "findings.csv", "invocations.csv", "issues.csv", "role_effort.csv"]
OTHER_REPO = "example-owner/other.repo"
LINKS = ("linked", "ambiguous_origin", "before_homologation", "no_origin")
HOMOLOGATION = ("first_to_homologation_at", "first_to_homologation_source", "last_to_homologation_at",
                "last_to_homologation_source")
OPENED = at("12:00")
SENTINEL = "=zq9sentinel"
# The header of d47b6fa, before issue #104: decision record 0007 (point 7) depends on it.
INVOCATIONS_HEADER = (
    b"repo_alias,issue_number,role,phase,cycle,link,started_at,ended_at,active_min,human_wait_min,idle_min,idle_cap_s,"
    b"tokens_input,tokens_output,tokens_cache_creation,tokens_cache_read,tokens_total,cost_usd_eq,price_table_version,"
    b"model_id,models,tool,toolkit_sha,incomplete\n"
)
# A `gh api graphql --paginate` that answers the documented queries from $HOME/server.json ({repository: issues}): it
# returns only the selected fields, at most 100 nested nodes and 50 issues per page, and prints each page through jq.
FAKE_GH = r'''
import json, os, re, subprocess, sys
argv = sys.argv[1:]
assert argv[:3] == ["api", "graphql", "--paginate"], argv[:3]
values = dict(text.split("=", 1) for option, text in zip(argv, argv[1:]) if option == "-f")
jq = argv[argv.index("--jq") + 1]
home = os.environ["HOME"]
tokens = re.findall(r"\.\.\. on \w+|\w+:\w+|\w+|\([^()]*\)|[{}]", values["query"])
position = 0

def selection():
    """[(alias, field, arguments, subselection)], the field of an inline fragment being its type."""
    global position
    found = []
    while tokens[position] != "}":
        name, arguments, inner = tokens[position], "", None
        position += 1
        if tokens[position].startswith("("):
            arguments, position = tokens[position], position + 1
        if tokens[position] == "{":
            position += 1
            inner = selection()
        alias, _, field = name.rpartition(":")
        found.append((alias or field, field, arguments, inner))
    position += 1
    return found

def connection(nodes, size, inner):
    return picked({"pageInfo": {"hasNextPage": len(nodes) > size, "endCursor": "c"}, "nodes": nodes[:size]}, inner)

def picked(value, fields):
    if fields is None or value is None:
        return value
    if isinstance(value, list):
        return [picked(item, fields) for item in value]
    result = {}
    for alias, field, arguments, inner in fields:
        if alias.startswith("... on "):
            if value["__typename"] == alias[7:]:
                result.update(picked(value, inner))
        elif field in ("comments", "timelineItems"):
            size = int(re.search(r"first:(\d+)", arguments).group(1))
            nodes = value[field]
            if field == "timelineItems":
                types = re.search(r"itemTypes:\[([^]]*)\]", arguments).group(1).split(",")
                names = ["".join(part.capitalize() for part in kind.split("_")) for kind in types]
                nodes = [node for node in nodes if node["__typename"] in names]
            result[alias] = connection(nodes, size, inner)
        else:
            result[alias] = picked(value[field], inner)
    return result

while tokens[position] != "{":
    position += 1
position += 1
(_, _, _, repository_fields), = selection()
issues = json.load(open(home + "/server.json"))[values["r"]]
for start in range(0, max(len(issues), 1), 50):
    answer = {}
    for alias, field, _, inner in repository_fields:
        if field == "issues":
            answer[alias] = picked({"pageInfo": {"hasNextPage": start + 50 < len(issues), "endCursor": "c"},
                                    "nodes": issues[start:start + 50]}, inner)
        else:
            answer[alias] = values["o"] + "/" + values["r"]
    text = json.dumps({"data": {"repository": answer}})
    sent = subprocess.run(["jq", "-c", jq], input=text, text=True, capture_output=True, check=True).stdout
    open(home + "/sent", "a").write(sent)
    sys.stdout.write(sent)
'''


def configured(since: str | None = None, skipped: tuple = ()) -> dict:
    config = copy.deepcopy(CONFIG)
    config["repos"][REPO]["skip_issues"] = list(skipped)

    if since is not None:
        config["repos"][REPO]["escaped_tracking_since"] = since

    return config


def documentation() -> str:
    return (REPO_ROOT / "docs/process-metrics.md").read_text(encoding="utf-8")


class CommandTestCase(ExtractorTestCase):
    """Runs the command in a subprocess, without docstrings and assertions, from a directory outside the checkout."""

    options: tuple = ("-OO",)

    def run_main(self, *argv: object, env: dict | None = None, umask: int = -1) -> int:
        result = subprocess.run([sys.executable, *self.options, str(SCRIPT), *(str(arg) for arg in argv)], cwd=self.tmp,
                                text=True, env={**os.environ, **(env or {})}, umask=umask, capture_output=True,
                                timeout=120, check=False)
        self.stdout, self.stderr = result.stdout, result.stderr

        return result.returncode

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def found(self, *issues: dict, **kwargs: object) -> dict[tuple[str, str], tuple[str, str, str]]:
        """{(alias, issue): (origin, opened, link)}; the summary has one count per link."""
        self.extract(*issues, **kwargs)

        return self.defects()

    def defects(self) -> dict[tuple[str, str], tuple[str, str, str]]:
        rows = self.rows("escaped_defects")

        for link in LINKS:
            self.assertEqual(self.counted(f"escaped_{link}"), sum(row["link"] == link for row in rows))

        self.assertEqual(self.counted("escaped_defects.csv"), len(rows))

        return {(row["repo_alias"], row["issue_number"]): (row["origin_issue_number"], row["opened_at"], row["link"])
                for row in rows}

    def counted(self, name: str) -> int:
        (value,) = re.findall(rf"^{re.escape(name)}: (\d+)(?: rows)?$", self.stdout, re.MULTILINE)

        return int(value)


class HomologationTests(CommandTestCase):
    def moments(self, *comments: dict, events: tuple = (), **kwargs: object) -> tuple[str, ...]:
        row = self.issue_row(*comments, events=list(events), **kwargs)

        return tuple(row[name] for name in HOMOLOGATION)

    def test_ac1_the_earliest_board_event_of_the_configured_project_is_the_first(self) -> None:
        """The hand check, next to an earlier transition, another project, no project and the other status."""
        early = comment([header(1), transition("to_homologation", at("09:00"))], at("09:01"))
        events = (board("To Homologation", at("15:00")), board("To Homologation", at("10:00")),
                  board("To Homologation", at("08:00"), project="PVT_other"),
                  board("To Homologation", at("08:00"), project=None), board("Homologation", at("07:00")))
        expected = (at("10:00"), "board", at("15:00"), "board")

        for order in (events, events[::-1]):
            self.assertEqual(self.moments(early, events=order), expected)

    def test_ac1_one_entry_is_both_the_first_and_the_last(self) -> None:
        self.assertEqual(self.moments(events=(board("To Homologation", at("10:00")),)), (at("10:00"), "board") * 2)

    def test_ac1_ac2_only_transitions_give_the_lowest_cycle_then_the_time(self) -> None:
        second = comment([header(2), transition("to_homologation", at("08:00"))], at("13:00"), 2)
        first = comment([header(1), transition("to_homologation", at("12:00")), transition("to_homologation", at("11:00")),
                         transition("testing", at("06:00"))], at("12:30"), 1)

        for order in ((first, second), (second, first)):
            self.assertEqual(self.moments(*order, events=(board("Doing", at("05:00")),)),
                             (at("11:00"), "transition", at("08:00"), "transition"))

    def test_ac2_without_an_entry_both_moments_are_empty(self) -> None:
        untrusted = comment([header(1), transition("to_homologation", at("09:00"))], at("09:01"), login="intruder")
        self.assertEqual(self.moments(untrusted, events=(board("To Homologation", at("09:00"), project="PVT_other"),)),
                         ("",) * 4)

    def test_ac1_ac4_the_new_columns_are_next_to_their_neighbours(self) -> None:
        self.extract(issue(1))
        names = list(self.rows("issues")[0])
        effort = (self.out / "role_effort.csv").read_text(encoding="utf-8").strip().split(",")
        position = names.index("first_to_homologation_at")
        self.assertEqual(names[position - 1:position + 4], ["eff_eligible", *HOMOLOGATION])
        self.assertEqual(names[names.index("closed_reason") + 1], "escaped_tracked")
        self.assertEqual(effort[effort.index("invocations_transcript") + 1:][:3],
                         ["checks_run", "checks_blocked", "estimate_min"])


class CheckCountTests(CommandTestCase):
    def test_ac3_only_the_valid_records_of_kept_blocks_are_summed(self) -> None:
        """The hand check, with a rejected line, a block published twice, another account and the main agent's work."""
        first = [header(1), invocation("qa", 1, "not_ready", run=6, blocked=1), invocation("qa", 1, "ready", run=4),
                 invocation("qa", 1, "ready", run=1001), invocation("qa", 1, "ready", run=5, blocked=-1),
                 invocation("dev", 1, "complete", 10, run=3, blocked=2), invocation("dev", 1, "complete", run=0)]
        self.extract(issue(1, [comment(planning("qa", "reviewer"), at("08:00"), 1), comment(first, at("11:00"), 2),
                               comment(first, at("11:30"), 3), comment([header(1), invocation("qa", 1, "ready", run=9)],
                                                                       at("11:00"), 4, login="intruder")],
                           [board("Doing", at("10:00"))]))
        rows = {(row["role"], row["cycle"]): (row["invocations"], row["checks_run"], row["checks_blocked"])
                for row in self.rows("role_effort")}
        self.assertEqual(rows, {("qa", "1"): ("2", "10", "1"), ("dev", "1"): ("2", "3", "2"),
                                ("reviewer", ""): ("0", "", "")})

    def test_ac3_a_row_known_only_from_transcripts_has_unknown_checks(self) -> None:
        self.transcript("qa", said(at("10:01"), issue_line()), reply("m1", at("10:03")), role="qa")
        self.transcript("plan", said(at("09:01"), issue_line(phase="estimate")), reply("m2", at("09:03")), role="dev")
        self.transcript("dev", said(at("10:01"), issue_line()), reply("m3", at("10:03")), role="dev")
        block = [header(1), invocation("dev", 1, "complete", run=2), transition("review", at("10:30"))]
        self.measure(issue(1, [comment(block, at("11:00"))]))
        rows = {(row["role"], row["phase"]): (row["invocations_transcript"], row["checks_run"], row["checks_blocked"])
                for row in self.rows("role_effort")}
        self.assertEqual(rows, {("qa", "execution"): ("1", "", ""), ("dev", "estimation"): ("1", "", ""),
                                ("dev", "execution"): ("1", "2", "0")})


class TrackingTests(CommandTestCase):
    def test_ac4_each_repository_has_its_own_start(self) -> None:
        config = configured("2026-01-05")
        config["repos"][OTHER_REPO] = {"alias": "p2", "kind": "client"}
        issues = [delivered(1, "2026-01-04T23:59:59Z"), delivered(2, "2026-01-05T00:00:00Z"), delivered(3, None)]
        # Returned after the date, but first delivered before it.
        issues.append(issue(4, events=[board("To Homologation", "2026-01-04T10:00:00Z"), board("To Homologation", at("10:00"))]))
        block = comment([header(1), transition("to_homologation", at("09:00"))], at("09:01"))
        local = self.local(6, [header(1), transition("to_homologation", at("09:00"))])
        self.assertEqual(self.run_pages([page([*issues, issue(5, [block])])], [page(issues, repo=OTHER_REPO)],
                                        config=config, local_dir=local), 0, self.stderr)
        self.assertEqual({(row["repo_alias"], row["issue_number"]): row["escaped_tracked"] for row in self.rows("issues")}, {
            ("p1", "1"): "false", ("p1", "2"): "true", ("p1", "3"): "", ("p1", "4"): "false", ("p1", "5"): "true",
            ("p1", "6"): "", ("p2", "1"): "false", ("p2", "2"): "false", ("p2", "3"): "", ("p2", "4"): "false"})

    def test_ac5_a_refused_start_names_only_the_repository_and_keeps_the_files(self) -> None:
        self.extract(issue(1))
        before = self.files()

        for field, value, category in (
            ("escaped_tracking_since", "2027-02-29", "invalid_field"), ("escaped_tracking_since", SENTINEL, "invalid_field"),
            ("escaped_tracking_since", "2026-01-05 ", "invalid_field"), ("escaped_tracking_since", 20260105, "invalid_field"),
            ("escaped_tracking_since", None, "invalid_field"), ("escaped_tracking_since", {}, "invalid_field"),
            ("escaped_tracking_sinse", "2026-01-05", "unknown_field"), (SENTINEL, "2026-01-05", "unknown_field"),
        ):
            with self.subTest(field=field, value=value):
                config = configured()
                config["repos"][OTHER_REPO] = {"alias": "p2", "kind": "own", field: value}
                self.assertEqual(self.run_pages([page([issue(2)])], config=config), 2)
                self.assertEqual((self.stdout, self.stderr), ("", f"error: config: repository 2: {category}\n"))
                self.assertEqual(self.files(), before)

    def test_ac56_the_documented_config_is_accepted_with_and_without_the_start(self) -> None:
        (example,) = re.findall(r'```json\n(\{"trusted_logins".*?)\n```', documentation(), re.DOTALL)
        (start,) = re.findall(r'`"escaped_tracking_since":"([0-9-]+)"`', documentation())
        config = json.loads(example)
        ((repository, entry),) = config["repos"].items()
        self.assertNotIn("escaped_tracking_since", entry)
        moves = [board("To Homologation", f"{start}T00:00:00Z", project=entry["project"])]

        for expected in ("false", "true"):
            self.assertEqual(self.run_pages([page([issue(1, events=moves)], repo=repository)], config=config), 0, self.stderr)
            self.assertEqual(self.rows("issues")[0]["escaped_tracked"], expected)
            entry["escaped_tracking_since"] = start


class EscapedDefectTests(CommandTestCase):
    def test_ac8_the_last_trusted_label_event_decides_the_row(self) -> None:
        removed = escaped(at("10:00"), added=False)
        issues = [
            defect(10), defect(9, escaped(name="ESCAPED-Defect")), defect(8, escaped(), escaped(added=False)),
            defect(7, escaped(), removed), defect(6, escaped(), removed, escaped(at("10:01"))),
            defect(5, escaped(), closed=at("18:00"), reason="DUPLICATE"), defect(4, escaped(name="escaped")),
            defect(3, escaped(), escaped(at("11:00"), added=False, login="intruder")),
            defect(2, escaped(login=LOGIN.upper())), issue(1),
        ]
        local = self.local(11, [header(1), transition("to_homologation", at("09:00"))])
        expected = [("p1", str(number)) for number in (2, 3, 5, 6, 8, 9, 10, 12)]

        for order in (issues, issues[::-1]):
            found = self.found(*order, defect(12), defect(13), config=configured(skipped=(13,)), local_dir=local)
            self.assertEqual(list(found), expected)
            self.assertEqual(set(found.values()), {("", OPENED, "no_origin")})

    def test_ac8_no_labelled_issue_gives_the_header_only(self) -> None:
        self.assertEqual(self.found(issue(1), delivered(2, at("10:00"), reference(1))), {})
        self.assertEqual(self.files()["escaped_defects.csv"], b"repo_alias,issue_number,origin_issue_number,opened_at,link\n")

    def test_ac9_each_link_in_one_run_over_two_pages_and_repositories(self) -> None:
        config = configured()
        config["repos"][OTHER_REPO] = {"alias": "a2", "kind": "client"}
        origins = [delivered(1, at("10:00"), reference(20), reference(20), reference(21)),
                   delivered(2, OPENED, reference(21), reference(24)), delivered(3, "2026-01-05T12:00:01Z", reference(22), reference(20)),
                   delivered(4, None, reference(23), reference(20))]
        labelled = [defect(number) for number in (20, 21, 22, 23, 24, 25)]
        mine = [page(labelled, more=True), page(origins)]
        # The same numbers, with the origins the other way round.
        other = [page([defect(20), delivered(1, None, reference(20)), delivered(2, at("10:00"), reference(20))], repo=OTHER_REPO)]
        expected = {("a2", "20"): ("2", OPENED, "linked"), ("p1", "20"): ("1", OPENED, "linked"),
                    ("p1", "21"): ("", OPENED, "ambiguous_origin"), ("p1", "22"): ("", OPENED, "before_homologation"),
                    ("p1", "23"): ("", OPENED, "no_origin"), ("p1", "24"): ("2", OPENED, "linked"),
                    ("p1", "25"): ("", OPENED, "no_origin")}

        for exports in ((mine, other), (other, [page(origins[::-1], more=True), page(labelled[::-1])])):
            self.assertEqual(self.run_pages(*exports, config=config), 0, self.stderr)
            self.assertEqual(list(self.defects().items()), list(expected.items()))

    def test_ac9_a_defect_can_be_the_origin_of_another_one(self) -> None:
        chain = defect(7, escaped(), board("To Homologation", at("11:00")), references=[reference(8), reference(7)])
        self.assertEqual(self.found(chain, defect(8, created=at("14:00")), delivered(1, at("10:00"), reference(7))), {
            ("p1", "7"): ("1", OPENED, "linked"), ("p1", "8"): ("7", at("14:00"), "linked")})

    def test_ac9_a_random_dataset_matches_the_written_rule(self) -> None:
        """A seeded dataset that mixes trust, source and moment, against the criterion's own words."""
        rng = random.Random(104)
        origins, expected = [], {}
        mentions: dict[int, list[tuple[int, str | None]]] = {}

        for number in range(1, 61):
            moment = rng.choice([None, at("10:00"), at("11:59"), OPENED, at("12:01"), at("15:00")])
            references = []

            for source in rng.sample(range(100, 140), 4):
                kind = rng.choice(["good"] * 4 + ["login", "bot", "deleted", "cross", "pull"])
                fields = {"login": {"login": "intruder"}, "bot": {"typename": "Bot"}, "deleted": {"login": None},
                          "cross": {"cross": True}}.get(kind, {})
                references.append(reference(None if kind == "pull" else source, **fields))

                if kind == "good" and number not in (5, 6):
                    mentions.setdefault(source, []).append((number, moment))

            origins.append(delivered(number, moment, *references))

        for source in range(100, 140):
            candidates = mentions.get(source, [])
            before = [number for number, moment in candidates if moment and moment <= OPENED]

            if len(before) == 1:
                expected["p1", str(source)] = (str(before[0]), OPENED, "linked")
            elif len(before) > 1:
                expected["p1", str(source)] = ("", OPENED, "ambiguous_origin")
            elif any(moment for _, moment in candidates):
                expected["p1", str(source)] = ("", OPENED, "before_homologation")
            else:
                expected["p1", str(source)] = ("", OPENED, "no_origin")

        self.assertEqual({link for *_, link in expected.values()}, set(LINKS))
        issues = origins + [defect(source) for source in range(100, 140)]
        rng.shuffle(issues)
        self.assertEqual(self.found(*issues, config=configured(skipped=(5, 6))), expected)

    def test_ac10_what_is_not_trusted_neither_links_nor_hides_a_link(self) -> None:
        bad = {
            "untrusted": reference(7, login="intruder"), "bot": reference(7, typename="Bot"),
            "organization": reference(7, typename="Organization"), "deleted": reference(7, login=None),
            "pull request": {**reference(None), "source": {"__typename": "PullRequest", "number": 7}},
            "another repository": reference(7, cross=True),
        }
        self.assertEqual(self.found(defect(7), delivered(1, at("10:00"), *bad.values())), {("p1", "7"): ("", OPENED, "no_origin")})

        for name, mention in bad.items():
            with self.subTest(case=name):
                found = self.found(defect(7), delivered(1, at("10:00"), mention), delivered(2, at("10:00"), mention, reference(7)))
                self.assertEqual(found, {("p1", "7"): ("2", OPENED, "linked")})

    def test_ac10_a_mention_inside_the_origin_does_not_link(self) -> None:
        """The event is on the defect: the mention came from the origin."""
        self.assertEqual(self.found(defect(7, references=[reference(1)]), delivered(1, at("10:00"))),
                         {("p1", "7"): ("", OPENED, "no_origin")})

    def test_ac10_skipping_an_origin_leaves_the_others_as_documented(self) -> None:
        """An ambiguous origin becomes a link to the other one, as the documentation warns."""
        issues = (defect(7), delivered(1, at("10:00"), reference(7)), delivered(2, at("10:00"), reference(7)))
        local = self.local(3, [header(1), transition("to_homologation", at("09:00"))])
        links = [self.found(*issues, config=configured(skipped=skipped), local_dir=local)["p1", "7"][::2]
                 for skipped in ((), (1,), (1, 2))]
        self.assertEqual(links, [("", "ambiguous_origin"), ("2", "linked"), ("", "no_origin")])

    def test_ac10_the_label_by_other_accounts_is_counted_and_gives_no_row(self) -> None:
        others = [defect(1, escaped(login="intruder")), defect(2, escaped(login=None)),
                  defect(3, {**escaped(), "actor": {"__typename": "Bot", "login": LOGIN}}),
                  defect(4, escaped(login="intruder"), escaped(at("10:00"), added=False, login="intruder")),
                  defect(5, escaped(login="intruder"), escaped(at("10:00"))), defect(6, escaped(login="intruder"))]
        self.assertEqual(list(self.found(*others, config=configured(skipped=(6,)))), [("p1", "5")])
        self.assertEqual(self.counted("escaped_labels_untrusted"), 3)


class OutputTests(CommandTestCase):
    def noisy(self) -> list[dict]:
        strange = {**reference(7), "source": {"__typename": SENTINEL, "number": SENTINEL, "title": SENTINEL}}
        hostile = issue(1, events=[board("To Homologation", at("10:00")), label(at("09:00"), name=SENTINEL),
                                   escaped(login=SENTINEL), {**escaped(), SENTINEL: SENTINEL}],
                        references=[reference(7), reference(7, login=SENTINEL), strange, {"__typename": SENTINEL},
                                    {**reference(7), SENTINEL: SENTINEL, "url": SENTINEL}])
        hostile["title"] = hostile[SENTINEL] = SENTINEL

        return [hostile, defect(7, escaped(), escaped(at("10:00"), name=f"escaped-defect{SENTINEL}", added=False))]

    def test_ac11_hostile_text_reaches_no_output(self) -> None:
        self.assertEqual(self.found(*self.noisy())["p1", "7"], ("1", OPENED, "linked"))
        written = b"".join(self.files().values()).decode() + self.stdout + self.stderr
        self.assertNotIn(SENTINEL.strip("="), written)

        for text in self.stdout.splitlines():
            self.assertRegex(text, r"^[a-z_.]+: [0-9]+( rows)?$")

        self.assertEqual(self.stderr, "")

    def test_ac11_the_five_files_are_private_and_the_same_on_every_run(self) -> None:
        runs = []

        for seed, options in itertools.product((1, 2), ((), ("-OO",))):
            self.options = options
            argv = ["--config", self.write("config.json", CONFIG), "--out", self.out,
                    "--export", self.write("export-1.jsonl", json_lines([page(self.noisy()[::-1 if seed == 2 else 1])]))]
            env = {"PYTHONHASHSEED": str(seed), "TZ": "Asia/Tokyo", "LC_ALL": "C"}
            self.assertEqual(self.run_main(*argv, env=env, umask=0), 0, self.stderr)
            runs.append((self.files(), self.stdout))
            self.assertEqual({path.stat().st_mode & 0o777 for path in self.out.iterdir()}, {0o600})

        self.assertEqual(sorted(runs[0][0]), FILES)
        self.assertEqual([run == runs[0] for run in runs], [True] * 4)

    def test_ac11_a_refused_run_leaves_the_five_files_of_the_run_before(self) -> None:
        self.extract(*self.noisy())
        before = self.files()
        bad = defect(7, references=[reference(1), {**reference(2), "isCrossRepository": SENTINEL}])
        truncated = issue(7)
        truncated["references"]["pageInfo"]["hasNextPage"] = True

        for pages, category in (([page([issue(1), bad])], "invalid_field"), ([page([issue(1), truncated])], "nested_page_incomplete"),
                                ([page([issue(1), defect(7, references=[None])])], "missing_field")):
            with self.subTest(category=category):
                self.assertEqual(self.run_pages(pages), 2)
                self.assertEqual((self.stdout, self.stderr), ("", f"error: export 1: issue 2: {category}\n"))
                self.assertEqual(self.files(), before)

    def test_ac11_a_link_or_a_directory_in_the_place_of_the_new_file_is_refused(self) -> None:
        target = self.write("target.csv", "untouched")

        for kind in ("link", "directory"):
            with self.subTest(kind=kind):
                self.out = self.tmp / kind
                self.out.mkdir()
                place = self.out / "escaped_defects.csv"

                if kind == "link":
                    place.symlink_to(target)
                else:
                    place.mkdir()

                self.assertEqual(self.run_pages([page([defect(7)])]), 2, self.stdout)
                self.assertEqual([path.name for path in self.out.iterdir()], ["escaped_defects.csv"])
                self.assertEqual(target.read_text(encoding="utf-8"), "untouched")

    def test_ac12_the_escaped_defects_change_no_other_file(self) -> None:
        """Labels and references move only their own file."""
        records = [comment(planning("dev"), at("09:00"), 1),
                   comment([header(1), invocation("dev", 1, "complete"), estimate("qa")], at("11:00"), 2)]
        events = [board("Doing", at("10:00")), board("To Homologation", at("12:00"))]
        seen = []

        for more, references in (([], []), ([escaped(), escaped(login="intruder")], [reference(2), reference(None)])):
            self.extract(issue(1, records, events + more, references=references), issue(2, events=more))
            files = self.files()
            seen.append((len(files.pop("escaped_defects.csv").splitlines()), files))

        self.assertEqual([size for size, _ in seen], [1, 3])
        self.assertEqual(seen[0][1], seen[1][1])

    def test_ac12_the_measured_invocations_keep_their_header_and_are_read_back(self) -> None:
        self.transcript("dev", said(at("10:01"), issue_line()), reply("m1", at("10:03")))
        issues = (issue(1, [comment([header(1), invocation("dev", 1, "complete")], at("11:00"))]), defect(7))
        self.measure(*issues)
        written = self.files()["invocations.csv"]
        self.assertTrue(written.startswith(INVOCATIONS_HEADER))
        self.assertEqual(len(written.splitlines()), 2)
        previous = self.write("previous.csv", written.decode())
        (self.tmp / "empty").mkdir()
        argv = [*self.telemetry_argv(*issues, projects=(), previous=previous), "--transcripts", self.tmp / "empty"]
        self.assertEqual(self.run_main(*argv), 0, self.stderr)
        self.assertEqual(self.files()["invocations.csv"], written)

    def test_ac7_an_export_of_the_earlier_command_is_refused(self) -> None:
        for field in ("references", "createdAt"):
            with self.subTest(field=field):
                old = issue(1)
                del old[field]
                self.assert_refused(self.run_pages([page([old])]), "error: export 1: issue 1: missing_field\n")


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "jq or bash is not installed")
class DocumentedCommandTests(unittest.TestCase):
    """The documented commands against a server that knows more than they ask for."""

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="process-metrics-report-")).resolve()
        self.addCleanup(shutil.rmtree, self.home)
        blocks = [text for text in re.findall(r"```bash\n(.*?)```", documentation(), re.DOTALL) if "gh api graphql" in text]
        self.export_command, self.truncation_command = blocks
        self.out = self.home / "process-metrics-csv"

        for name in ("bin", "tmp", "local", ".config/process-metrics", ".claude/projects/-a"):
            (self.home / name).mkdir(parents=True)

        (self.home / "bin/fake_gh.py").write_text(FAKE_GH, encoding="utf-8")
        gh = self.home / "bin/gh"
        gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "$HOME/bin/fake_gh.py" "$@"\n', encoding="utf-8")
        gh.chmod(0o755)

    def serve(self, *issues: dict) -> None:
        """Every node also has the text the queries must not ask for."""
        private = {name: SENTINEL for name in ("title", "url", "bodyText", "bodyHTML", "resourcePath", "id")}
        served = []

        for node in issues:
            node = {**copy.deepcopy(node), **private, "body": SENTINEL, "author": {"__typename": "User", "login": SENTINEL}}
            timeline = node.pop("references")["nodes"] + node["timelineItems"]["nodes"]
            # The numbers a pull request's source must not bring, and a type neither connection asks for.
            timeline.append({"__typename": "ClosedEvent", "createdAt": at("10:00"), **private})

            for event in timeline:
                event.update(private)

                if "source" in event:
                    event["source"].update({**private, "number": event["source"].get("number", 999999), "body": SENTINEL,
                                            "repository": {"nameWithOwner": SENTINEL}})

            for text in node["comments"]["nodes"]:
                text.update(private)

            served.append({**node, "comments": node["comments"]["nodes"], "timelineItems": timeline})

        (self.home / "server.json").write_text(json.dumps({REPO.split("/")[1]: served}), encoding="utf-8")

    def run_command(self, command: str, config: dict = CONFIG) -> subprocess.CompletedProcess:
        (self.home / ".config/process-metrics/config.json").write_text(json.dumps(config), encoding="utf-8")

        for old, new in (("/path/to/ifdev-agent-team", str(REPO_ROOT)), ('"OWNER/REPO" "OWNER/OTHER-REPO"', f'"{REPO}"'),
                         ('"PROJECT-SLUG" "WORKTREE-SLUG"', '"-a"'), ('o="OWNER"', f'o="{REPO.split("/")[0]}"'),
                         ('r="REPO"', f'r="{REPO.split("/")[1]}"')):
            command = command.replace(old, new)

        env = {**os.environ, "HOME": str(self.home), "TMPDIR": str(self.home / "tmp"), "PROCESS_METRICS_DIR": str(self.home / "local"),
               "PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        result = subprocess.run(["bash", "-c", command], cwd=self.home, env=env, capture_output=True, text=True, timeout=120,
                                check=False)
        self.assertEqual(list((self.home / "tmp").iterdir()), [])

        return result

    def escaped_rows(self) -> list[str]:
        return (self.out / "escaped_defects.csv").read_text(encoding="utf-8").splitlines()[1:]

    def test_ac6_the_documented_export_gets_what_the_extractor_needs_and_no_text(self) -> None:
        plain = comment(f"ordinary {SENTINEL}", at("09:00"), 1, login="intruder")
        block = comment([header(1), invocation("qa", 1, "ready", run=6, blocked=1)], at("11:00"), 2)
        mentions = [reference(60), reference(60), reference(None, login=f"{SENTINEL}-bot"), reference(61, login="someone"),
                    reference(62, cross=True, login=f"{SENTINEL}-fork"), reference(64, login=None)]
        fillers = [issue(number) for number in range(2, 60)]
        # 63 issues: the defects are on the second page, away from their origin.
        self.serve(issue(1, [plain, block], [board("To Homologation", at("15:00")), board("To Homologation", at("10:00"))],
                         references=mentions), *fillers, *(defect(number) for number in (60, 61, 62, 64)))
        result = self.run_command(self.export_command, configured("2026-01-05"))
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.escaped_rows(), [f"p1,60,1,{OPENED},linked", *(f"p1,{n},,{OPENED},no_origin" for n in (61, 62, 64))])
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), FILES)
        row = (self.out / "issues.csv").read_text(encoding="utf-8").splitlines()[1]
        self.assertIn(f",{at('10:00')},board,{at('15:00')},board,,,true,", row)
        sent = (self.home / "sent").read_text(encoding="utf-8")
        self.assertEqual(len(sent.splitlines()), 2)

        # No text, and nothing of the mentions that can never link: not the pull request's account or number.
        for text in (SENTINEL, "PullRequest", "999999", "ClosedEvent"):
            self.assertNotIn(text, sent + result.stdout)

        first = json.loads(sent.splitlines()[0])["data"]["repository"]["issues"]["nodes"][0]
        self.assertEqual([node["source"] for node in first["references"]["nodes"]],
                         [{"__typename": "Issue", "number": number} for number in (60, 60, 61, 64)])
        self.assertEqual(set(first), {"number", "createdAt", "closedAt", "stateReason", "comments", "timelineItems", "references"})

    def test_ac7_more_than_100_references_stop_the_run_until_the_listed_issue_is_skipped(self) -> None:
        """Pull requests fill the page too, although the filter drops them from the export."""
        full = issue(1, events=[board("To Homologation", at("10:00"))], references=[reference(None)] * 99 + [reference(7)])
        over = issue(2, events=[board("To Homologation", at("10:00"))], references=[reference(7)] + [reference(None)] * 100)
        self.serve(full, over, defect(7))
        result = self.run_command(self.export_command)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (2, "", "error: export 1: issue 2: nested_page_incomplete\n"))
        self.assertFalse(self.out.exists())
        listed = self.run_command(self.truncation_command)
        self.assertEqual((listed.returncode, listed.stdout, listed.stderr), (0, "2\n", ""))
        result = self.run_command(self.export_command, configured(skipped=(2,)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.escaped_rows(), [f"p1,7,1,{OPENED},linked"])

    def test_ac7_each_connection_has_its_own_limit_and_is_listed(self) -> None:
        events = [board("Doing", at("10:00"))] * 60
        comments = [comment("text", at("10:00"), number) for number in range(1, 102)]
        self.serve(issue(1, events=events, references=[reference(9)] * 60), issue(2, comments), issue(3, events=events * 2),
                   issue(4, references=[reference(9, cross=True)] * 101), issue(5))
        listed = self.run_command(self.truncation_command)
        self.assertEqual((listed.returncode, listed.stdout), (0, "2\n3\n4\n"))
        result = self.run_command(self.export_command, configured(skipped=(2, 3, 4)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("issues_skipped: 3\n", result.stdout)


if __name__ == "__main__":
    unittest.main()

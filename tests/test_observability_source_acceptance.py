"""QA acceptance tests of issue #167, slices C1 and C2 of decision record 0012, from their acceptance criteria: the stack
skills name native features and open standards only (AC4), the new texts name no agent and no remote setup (AC6), and
the user-facing notes: the changelog entry, the decision record and the amendment of 0011 (AC7)."""

from __future__ import annotations

import re
import unittest

from test_observability_source import REFERENCE, SOURCE, STACK_SKILLS, SUB_ITEMS, observability_item, read

# AC4: SaaS vendors and products of monitoring, crash reporting, logging and analytics, written out here so a stack item
# that names one fails. Open standards (W3C Trace Context) and framework features (Actuator, Micrometer) are allowed.
VENDOR_PRODUCTS = ("Sentry", "Datadog", "New Relic", "Crashlytics", "Firebase", "Bugsnag", "Rollbar", "LogRocket",
                   "Honeycomb", "Dynatrace", "AppDynamics", "Splunk", "Elastic", "Grafana", "Instana", "Raygun",
                   "Better Stack", "Logtail", "Papertrail", "Loggly", "Sumo Logic", "Lightstep", "Application Insights",
                   "Azure Monitor", "CloudWatch", "Stackdriver", "Google Cloud", "AWS", "PostHog", "Amplitude",
                   "Mixpanel", "Segment", "Logflare", "Embrace", "Instabug")
# AC4: a word of each stack that only its own item would carry, so the four items are stack-specific, not one copy.
STACK_MARKERS = {
    "java-spring-dev": r"Actuator|Micrometer|MDC",
    "supabase-dev": r"Edge Functions?",
    "flutter-dev": r"FlutterError|PlatformDispatcher",
    "web-dev": r"ErrorHandler|unhandledrejection|error boundar",
}
CHANGELOG = read("CHANGELOG.md")
RECORD = "docs/decisions/0012-observability-in-the-development-flow.md"
# A phrase only this slice's entry carries: later slices of decision record 0012 add entries of their own.
ENTRY_PHRASE = "gain a short observability item with the stack's native features"


def unreleased(heading: str) -> str:
    section = CHANGELOG.split("\n## Unreleased\n", 1)[1].split("\n## ", 1)[0]

    return section.split(f"\n### {heading}\n", 1)[1].split("\n### ", 1)[0]


def changelog_entry() -> str:
    # The changelog wraps its lines: compare each entry as one line.
    entries = [" ".join(entry.split()) for entry in re.split(r"\n(?=- )", unreleased("Changed"))]
    entries = [entry for entry in entries if ENTRY_PHRASE in entry]

    if len(entries) != 1:
        raise AssertionError(f"expected one Unreleased entry for this slice, found {len(entries)}")

    return entries[0]


class StackItemAcceptanceTests(unittest.TestCase):
    """AC4: short, stack-specific items with native features and open standards only."""

    def test_ac4_each_stack_item_is_one_short_bullet_specific_to_its_stack(self) -> None:
        items = {skill: observability_item(read(f"core/skills/{skill}/SKILL.md")) for skill in STACK_SKILLS}

        self.assertEqual(len(set(items.values())), len(STACK_SKILLS))

        for skill, item in items.items():
            with self.subTest(skill=skill):
                self.assertTrue(item.startswith(f"- Observability, following {REFERENCE}:"))
                self.assertLessEqual(len(item.split()), 120)
                self.assertRegex(item, STACK_MARKERS[skill])

                for other, marker in STACK_MARKERS.items():
                    if other != skill:
                        self.assertNotRegex(item, marker)

    def test_ac4_no_new_text_names_a_saas_vendor_or_product(self) -> None:
        texts = {skill: observability_item(read(f"core/skills/{skill}/SKILL.md")) for skill in STACK_SKILLS}
        texts.update({f"{SOURCE} sub-item {index}": item for index, item in enumerate(SUB_ITEMS, 1)})
        texts["changelog entry"] = changelog_entry()

        for name, text in texts.items():
            for product in VENDOR_PRODUCTS:
                with self.subTest(text=name, product=product):
                    self.assertNotRegex(text, rf"\b{re.escape(product)}\b")


class NewTextAcceptanceTests(unittest.TestCase):
    """AC6: the user-facing note names no agent and no setup in a real project or remote environment."""

    def test_ac6_the_changelog_entry_names_no_devops_agent_or_remote_setup(self) -> None:
        entry = changelog_entry()

        self.assertNotIn("`devops` agent", entry)
        self.assertNotRegex(entry, r"(?i)\b(configure|set up|install|enable|deploy)\b")


class RecordAcceptanceTests(unittest.TestCase):
    """AC7: the changelog entry, the accepted decision record and the amendment of 0011."""

    def test_ac7_the_changelog_entry_is_under_unreleased_changed_and_names_the_four_stack_skills(self) -> None:
        entry = changelog_entry()

        self.assertIn("the observability step of the `devops` skill", entry)

        self.assertIn("See decision record 0012.", entry)

        for skill in STACK_SKILLS:
            with self.subTest(skill=skill):
                self.assertIn(f"`{skill}`", entry)

    def test_ac7_the_record_follows_the_format_of_the_earlier_records(self) -> None:
        header = read(RECORD).split("\n## Context\n", 1)[0]
        fields = re.compile(r"^- \*\*([A-Za-z ]+):\*\*", re.MULTILINE)

        # The header fields of the earlier records, in their order; a later "Amended by" line stays allowed.
        self.assertEqual([field for field in fields.findall(header) if field != "Amended by"],
                         ["Status", "Date", "Issue", "Approval"])
        self.assertIn("Amends 0011", header)

    def test_ac7_record_0011_is_marked_as_amended_by_0012_in_its_header(self) -> None:
        header = read("docs/decisions/0011-role-restructure.md").split("\n## Context\n", 1)[0]

        self.assertRegex(header, r"\n- \*\*Amended by:\*\* 0012 \(issue #167")


if __name__ == "__main__":
    unittest.main()

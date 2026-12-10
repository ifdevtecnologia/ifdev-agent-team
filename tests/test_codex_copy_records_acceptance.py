"""Acceptance tests for the cleanup of the Codex copy records (issue #69).

~/.ifdev-ai-tools/copies records the checksum of each Codex agent copy. A record whose destination became a
symlink names no copy any more and is dropped at the next rewrite (AC1); `uninstall.sh --dry-run` lists the record
cleanup the real run would do and changes nothing (AC2); docs/installation.md names the installer's real output (AC3).
Every cleanup test runs the real scripts on a copy of the toolkit with a temporary HOME passed only to the subprocesses.
"""

from __future__ import annotations

import hashlib
import os
import unittest

from test_codex_target import CODEX, CODEX_COPIED, COPIES_STATE, CodexTestCase
from test_install import REPO_ROOT, snapshot

DEV = ".codex/agents/dev.toml"
# A copied destination no item manages, as a record from another version or a hand edit leaves it.
UNLISTED = ".codex/agents/unlisted.toml"
FORGET = "would forget the copy record: "
DROP = f"would drop the copy records that are malformed or no longer name a copy: ~/{COPIES_STATE}"


class CopyRecordCleanupAcceptanceTests(CodexTestCase):
    def records(self) -> dict[str, str]:
        path = self.home / COPIES_STATE
        if not path.exists():
            return {}
        return {rel: checksum for checksum, rel in (line.split(" ", 1) for line in path.read_text().splitlines())}

    def append_record(self, rel: str) -> str:
        checksum = f"sha256:{hashlib.sha256(rel.encode()).hexdigest()}"
        (self.home / COPIES_STATE).parent.mkdir(parents=True, exist_ok=True)
        with (self.home / COPIES_STATE).open("a") as state:
            state.write(f"{checksum} {rel}\n")
        return checksum

    def test_ac1_a_record_of_a_dangling_symlink_is_dropped_at_the_install_rewrite(self) -> None:
        self.install(*CODEX)
        dangling = self.tmp / "nowhere.toml"
        (self.home / UNLISTED).symlink_to(dangling)
        self.append_record(UNLISTED)
        dist = self.repo / CODEX_COPIED[DEV]
        dist.write_bytes(dist.read_bytes() + b"# a newer version of the generated agent\n")

        result = self.run_script("install.sh")

        self.assert_ok(result)
        self.assertIn(f"updated: ~/{DEV}", result.stdout)
        self.assertEqual(set(self.records()), set(CODEX_COPIED))
        # The user's link is left as it was, still dangling.
        self.assertEqual(os.readlink(self.home / UNLISTED), str(dangling))
        self.assertFalse(dangling.exists())

    def test_ac2_dry_run_reports_the_pruning_of_malformed_records_alone_and_changes_nothing(self) -> None:
        self.write_home(COPIES_STATE, f"sha256: {DEV}\nnot a record\n")
        before = snapshot(self.home)

        dry = self.run_script("uninstall.sh", *CODEX, "--dry-run")

        self.assert_ok(dry)
        self.assertIn(DROP, dry.stdout)
        self.assertNotIn(FORGET, dry.stdout)
        self.assertEqual(snapshot(self.home), before)

        result = self.run_script("uninstall.sh", *CODEX)

        self.assert_ok(result)
        self.assert_absent(self.home / COPIES_STATE)

    def test_ac2_dry_run_of_a_clean_install_forgets_each_record_without_a_pruning_line(self) -> None:
        self.install(*CODEX)
        before = snapshot(self.home)

        dry = self.run_script("uninstall.sh", "--dry-run")

        self.assert_ok(dry)
        for rel in CODEX_COPIED:
            self.assertEqual(dry.stdout.count(f"{FORGET}~/{rel}\n"), 1, rel)
        # Every record names a copy: nothing is malformed or symlinked, so no pruning is announced.
        self.assertNotIn(DROP, dry.stdout)
        self.assertEqual(snapshot(self.home), before)

    def test_ac2_a_claude_only_uninstall_leaves_the_copy_records_alone(self) -> None:
        self.install("--target", "all")
        elsewhere = self.tmp / "elsewhere.toml"
        elsewhere.write_text('name = "elsewhere"\n')
        (self.home / UNLISTED).symlink_to(elsewhere)
        self.append_record(UNLISTED)
        with (self.home / COPIES_STATE).open("a") as state:
            state.write("not a record\n")
        copies = (self.home / COPIES_STATE).read_bytes()
        before = snapshot(self.home)

        dry = self.run_script("uninstall.sh", "--target", "claude", "--dry-run")

        self.assert_ok(dry)
        self.assertNotIn("copy record", dry.stdout)
        self.assertEqual(snapshot(self.home), before)

        result = self.run_script("uninstall.sh", "--target", "claude")

        self.assert_ok(result)
        self.assertEqual((self.home / COPIES_STATE).read_bytes(), copies)
        self.assert_copies()


class CopyRecordDocsAcceptanceTests(unittest.TestCase):
    """AC3: the documentation names adopted copies with the words the installer prints (asserted on the scripts'
    output in test_codex_target.py)."""

    def test_ac3_installation_docs_name_adopted_copies_as_the_installer_prints_them(self) -> None:
        docs = (REPO_ROOT / "docs/installation.md").read_text(encoding="utf-8")

        self.assertIn("`adopted:`", docs)
        self.assertIn("`would adopt:`", docs)


if __name__ == "__main__":
    unittest.main()

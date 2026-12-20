"""deploy/dolza/pcloud-sync: one-way backups of ~/Projects and ~/.srv, each with its own filters."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "deploy/dolza/pcloud-sync/pcloud-sync"


class PcloudSyncTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home, self.bin, self.calls = root / "home", root / "bin", root / "calls"
        self.home.mkdir()
        self.bin.mkdir()
        (self.home / ".runtime").mkdir()
        # rclone records each call, one argument per line, a blank line between
        # calls; hostname -f gives a fixed FQDN; flock always gets the lock
        # (and need not be installed where the gate runs).
        self.fake("rclone", f'printf "%s\\n" "$@" >> "{self.calls}"; echo >> "{self.calls}"')
        self.fake("hostname", "echo dolza.example.com")
        self.fake("flock", "exit 0")

    def fake(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def run_sync(self) -> list[list[str]]:
        env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HOME": str(self.home),
            "XDG_RUNTIME_DIR": str(self.home / ".runtime"),
        }
        subprocess.run(["bash", str(SCRIPT)], env=env, check=True, capture_output=True)
        return [c.splitlines() for c in self.calls.read_text().split("\n\n") if c.strip()]

    def assert_pass(self, call: list[str], src: str, dst: str, filters: list[str]) -> None:
        backup = "pcloud:Backups/Servers/dolza.example.com"
        self.assertEqual(call[:3], ["sync", f"{self.home}/{src}", f"{backup}/{dst}"])
        self.assertTrue(call[call.index("--backup-dir") + 1].startswith(f"{backup}/{dst}-deleted/"))
        given = [call[i + 1] for i, a in enumerate(call) if a == "--filter-from"]
        self.assertEqual(given, [f"{self.home}/.config/rclone/{f}" for f in filters])

    def test_projects_and_srv_each_sync_with_their_own_backup_dir_and_filters(self) -> None:
        projects, srv = self.run_sync()
        self.assert_pass(projects, "Projects", "Projects", ["filter.txt"])
        self.assert_pass(srv, ".srv", "srv", ["filter.txt", "srv-filter.txt"])

    def test_srv_filter_keeps_secrets_out(self) -> None:
        rules = (SCRIPT.parent / "srv-filter.txt").read_text().splitlines()
        for rule in (
            "- /agents/**",
            "- /trentina/data/tokens/**",
            "- /*/data/state/.claude/.credentials.json",
            "- /trentina/config/secrets.split",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, rules)


if __name__ == "__main__":
    unittest.main()

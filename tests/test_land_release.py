"""tools/land-release/josui-land-release: fail fast, never wait in silence.

On 2026-12-04 Prime passed "crunchtools/ashigaru", the script built
crunchtools/crunchtools/ashigaru, every `gh run view` errored, and it polled an
empty status for twenty minutes (a2329). These tests put a stub `gh` first on
PATH and check that a gh error, an empty status and a failed run each exit
non-zero at once, and that the success path still lands.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "tools/land-release/josui-land-release"

# The stub answers by subcommand from env vars and logs each call's args.
# GH_FAILS=N makes the first N calls fail, as a transient error would.
STUB = r"""#!/bin/bash
echo "$*" >> "$GH_LOG"
n=$(wc -l < "$GH_LOG")
[ "$n" -le "${GH_FAILS:-0}" ] && { echo "HTTP 502: transient" >&2; exit 1; }
case "$*" in
  *"--repo crunchtools/nosuchrepo"*)
    echo "GraphQL: Could not resolve to a Repository with the name 'crunchtools/nosuchrepo'." >&2; exit 1;;
  "run view "*"--json jobs"*) printf '%b' "${GH_JOBS:-}";;
  "run view "*) printf '%b' "$GH_RUN";;
  "pr list "*) [ -n "${GH_PR_LIST_ERR:-}" ] && { echo "$GH_PR_LIST_ERR" >&2; exit 1; }
    [ -e "$GH_LOG.merged" ] && printf '12\tMERGED' || printf '%b' "${GH_PR_ROW:-}";;
  "pr view "*"headRefOid"*) echo deadbeef;;
  "pr view "*) [ -e "$GH_LOG.merged" ] && echo MERGED || echo "${GH_PR_STATE:-MERGED}";;
  "pr checks "*) printf '%b' "${GH_CHECKS:-ci\\tpass\\n}"; exit "${GH_CHECKS_RC:-0}";;
  "pr merge "*) [ -n "${GH_MERGE_ERR:-}" ] && { echo "$GH_MERGE_ERR" >&2; exit 1; }
    touch "$GH_LOG.merged";;
  *) echo "stub gh: unexpected: $*" >&2; exit 1;;
esac
"""
SKOPEO = r"""#!/bin/bash
[ -n "${SKOPEO_ERR:-}" ] && { echo "$SKOPEO_ERR" >&2; exit 1; }
printf '{"Repository": "quay.io/crunchtools/x", "Tags": [%s]}\n' "$SKOPEO_TAGS"
"""


class LandReleaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(STUB)
        gh.chmod(0o755)
        skopeo = bindir / "skopeo"
        skopeo.write_text(SKOPEO)
        skopeo.chmod(0o755)
        self.log = Path(self.tmp.name) / "gh.log"
        self.log.touch()
        self.env = {
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "GH_LOG": str(self.log),
            "LAND_RELEASE_SLEEP": "0",
        }

    def land(self, *args: str, **env: str) -> tuple[subprocess.CompletedProcess[str], float]:
        start = time.monotonic()
        proc = subprocess.run(
            [str(SCRIPT), *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return proc, time.monotonic() - start

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines()

    def test_failed_run_exits_at_once_with_jobs_and_rerun_hint(self) -> None:
        proc, took = self.land(
            "ashigaru",
            "7.4.0",
            "47329342171",
            GH_RUN=r"completed\tfailure",
            GH_JOBS=r"  sdlc / check (push): failure\n",
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertLess(took, 10)
        self.assertIn("concluded failure", proc.stdout)
        self.assertIn("sdlc / check (push): failure", proc.stdout)
        self.assertIn("gh run rerun 47329342171 --failed --repo crunchtools/ashigaru", proc.stdout)
        self.assertFalse(any(c.startswith("pr ") for c in self.calls()))

    def test_cancelled_run_is_a_failure(self) -> None:
        proc, _ = self.land("ashigaru", "7.4.0", "1", GH_RUN=r"completed\tcancelled")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("concluded cancelled", proc.stdout)

    def test_owner_slash_name_is_not_doubled(self) -> None:
        proc, _ = self.land(
            "crunchtools/ashigaru", "7.4.0", "1", GH_RUN=r"completed\tsuccess", GH_PR_ROW=r"12\tMERGED"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(all("--repo crunchtools/ashigaru" in c for c in self.calls()), self.calls())

    def test_wrong_repo_exits_with_ghs_message(self) -> None:
        proc, took = self.land("nosuchrepo", "7.4.0", "1", GH_RUN="")
        self.assertEqual(proc.returncode, 2)
        self.assertLess(took, 10)
        self.assertIn("Could not resolve to a Repository", proc.stderr)
        self.assertEqual(len(self.calls()), 3)  # two retries, then out

    def test_persistent_gh_error_is_not_retried_forever(self) -> None:
        proc, took = self.land("ashigaru", "7.4.0", "1", GH_RUN="", GH_FAILS="99")
        self.assertEqual(proc.returncode, 2)
        self.assertLess(took, 10)
        self.assertIn("HTTP 502: transient", proc.stderr)
        self.assertEqual(len(self.calls()), 3)

    def test_empty_status_is_a_failure(self) -> None:
        proc, _ = self.land("ashigaru", "7.4.0", "1", GH_RUN="")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("returned no status", proc.stderr)

    def test_transient_gh_error_is_retried(self) -> None:
        proc, _ = self.land(
            "ashigaru", "7.4.0", "1", GH_RUN=r"completed\tsuccess", GH_PR_ROW=r"12\tMERGED", GH_FAILS="2"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dispatch ok", proc.stdout)

    def test_success_merges_release_pr(self) -> None:
        proc, _ = self.land("ashigaru", "7.4.0", "1", GH_RUN=r"completed\tsuccess", GH_PR_ROW=r"12\tOPEN")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dispatch ok", proc.stdout)
        self.assertIn(
            "pr merge 12 --repo crunchtools/ashigaru --squash --match-head-commit deadbeef", self.calls()
        )

    def test_failed_release_pr_check_exits_with_its_name(self) -> None:
        proc, _ = self.land(
            "ashigaru",
            "7.4.0",
            "1",
            GH_RUN=r"completed\tsuccess",
            GH_PR_ROW=r"12\tOPEN",
            GH_CHECKS=r"sdlc / check\tfail\t1m\turl\n",
            GH_CHECKS_RC="1",
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("release PR 12 FAILED:\n  sdlc / check", proc.stdout)
        self.assertFalse(any(c.startswith("pr merge") for c in self.calls()))

    def test_pr_checks_error_is_not_a_pass(self) -> None:
        proc, _ = self.land(
            "ashigaru",
            "7.4.0",
            "1",
            GH_RUN=r"completed\tsuccess",
            GH_PR_ROW=r"12\tOPEN",
            GH_CHECKS=r"HTTP 401: Bad credentials\n",
            GH_CHECKS_RC="1",
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("gh pr checks 12 failed: HTTP 401", proc.stderr)
        self.assertFalse(any(c.startswith("pr merge") for c in self.calls()))

    def test_run_still_going_after_40_polls_is_a_failure(self) -> None:
        proc, _ = self.land("ashigaru", "7.4.0", "1", GH_RUN=r"in_progress\t")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("still 'in_progress", proc.stdout)
        self.assertEqual(len(self.calls()), 40)

    def test_pr_list_error_is_not_a_silent_wait(self) -> None:
        proc, _ = self.land(
            "ashigaru", "7.4.0", "1", GH_RUN=r"completed\tsuccess", GH_PR_LIST_ERR="HTTP 403: rate limited"
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("HTTP 403: rate limited", proc.stderr)
        self.assertEqual(len([c for c in self.calls() if c.startswith("pr list")]), 3)

    def test_no_release_pr_is_a_failure(self) -> None:
        proc, _ = self.land("ashigaru", "7.4.0", "1", GH_RUN=r"completed\tsuccess", GH_PR_ROW=r"\t")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no release PR for 7.4.0 in crunchtools/ashigaru", proc.stdout)

    def test_refused_merge_is_reported(self) -> None:
        proc, _ = self.land(
            "ashigaru",
            "7.4.0",
            "1",
            GH_RUN=r"completed\tsuccess",
            GH_PR_ROW=r"12\tOPEN",
            GH_PR_STATE="OPEN",
            GH_MERGE_ERR="Pull request is not mergeable",
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("release PR 12 not merged: Pull request is not mergeable", proc.stdout)

    def test_image_tag_is_matched_exactly(self) -> None:
        args = ("ashigaru", "7.4.0", "1", "ashigaru")
        ok = {"GH_RUN": r"completed\tsuccess", "GH_PR_ROW": r"12\tMERGED"}
        proc, _ = self.land(*args, **ok, SKOPEO_TAGS='"7.3.0", "7.4.0"')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("image ashigaru:7.4.0 published", proc.stdout)
        proc, _ = self.land(*args, **ok, SKOPEO_TAGS='"7x4x0", "7.4.0-rc1"')
        self.assertEqual(proc.returncode, 1)
        self.assertIn("image not published", proc.stdout)
        proc, _ = self.land(*args, **ok, SKOPEO_ERR="unauthorized: access to the requested resource")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("skopeo list-tags ashigaru failed: unauthorized", proc.stderr)

    def test_bad_arguments_print_usage(self) -> None:
        for args in (
            (),
            ("ashigaru", "7.4.0"),
            ("ashigaru", "v7", "1"),
            ("ashigaru", "7.4.0garbage", "1"),
            ("ashigaru", "07.4.0", "1"),
            ("ashigaru", "7.4.0", "abc"),
            ("crunchtools/crunchtools/ashigaru", "7.4.0", "1"),
        ):
            proc, _ = self.land(*args)
            self.assertEqual(proc.returncode, 2, args)
            self.assertTrue(proc.stderr, args)


if __name__ == "__main__":
    unittest.main()

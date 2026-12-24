"""host-open: a seat's links open in Chrome on the desktop the seat runs on.

The request line is what xdg-open in crunchtools/claude writes; change one and
you change the other.
"""

from __future__ import annotations

import contextlib
import importlib.machinery
import io
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/host-open/host-open"


def load():
    loader = importlib.machinery.SourceFileLoader("host_open", str(TOOL))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("host_open", loader))
    loader.exec_module(module)
    return module


def line(**request) -> bytes:
    request.setdefault("seat", "Example 2 - Test")
    request.setdefault("urls", ["https://bank.example.com/"])
    return json.dumps(request).encode() + b"\n"


class HostOpenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.ho = load()
        self.tmp = tempfile.TemporaryDirectory()
        env = {"XDG_RUNTIME_DIR": self.tmp.name, "HOST_OPEN_BROWSER": ""}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        self.which = mock.patch.object(self.ho.shutil, "which", side_effect=lambda name: f"/usr/bin/{name}")
        self.which.start()
        self.run_patch = mock.patch.object(self.ho.subprocess, "run")
        self.calls = self.run_patch.start()
        self.calls.return_value = subprocess.CompletedProcess([], 0, b"", b"")

    def tearDown(self) -> None:
        mock.patch.stopall()
        self.tmp.cleanup()

    def argvs(self) -> list[list[str]]:
        return [c.args[0] for c in self.calls.call_args_list]

    def test_local_open_is_one_new_window_after_a_switch_terminator(self) -> None:
        urls = ["https://bank.example.com/", "http://card.example.org"]
        self.assertEqual(self.ho.handle(line(urls=urls)), "ok")
        browser = self.argvs()[0]
        self.assertEqual(browser[:5], ["systemd-run", "--user", "--collect", "--quiet", "--"])
        self.assertEqual(browser[5:], ["google-chrome-stable", "--new-window", "--", *urls])
        self.assertEqual(self.argvs()[1][0], "notify-send")

    def test_without_a_user_manager_the_browser_starts_directly(self) -> None:
        self.calls.return_value = subprocess.CompletedProcess([], 1, b"", b"")
        with mock.patch.object(self.ho.subprocess, "Popen") as popen:
            self.assertEqual(self.ho.handle(line()), "ok")
        self.assertEqual(popen.call_args.args[0][:3], ["google-chrome-stable", "--new-window", "--"])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_the_journal_gets_the_host_never_the_path(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.ho.handle(line(urls=["https://idp.example.com/auth?code=secret"]))
        self.assertIn("https://idp.example.com", err.getvalue())
        self.assertNotIn("secret", err.getvalue())

    def test_a_hung_systemd_run_falls_back_and_a_hung_notification_is_ignored(self) -> None:
        self.calls.side_effect = subprocess.TimeoutExpired(
            ["systemd-run", "https://idp.example.com/?code=secret"], 30
        )
        err = io.StringIO()
        with mock.patch.object(self.ho.subprocess, "Popen") as popen, contextlib.redirect_stderr(err):
            self.assertEqual(self.ho.handle(line()), "ok")
        popen.assert_called_once()
        self.assertIn("TimeoutExpired", err.getvalue())
        self.assertNotIn("secret", err.getvalue())

    def test_a_failed_launch_logs_the_reason_never_the_links(self) -> None:
        self.calls.side_effect = PermissionError(
            13, "Permission denied", "https://idp.example.com/?code=secret"
        )
        err = io.StringIO()
        with mock.patch.object(self.ho.subprocess, "Popen"), contextlib.redirect_stderr(err):
            self.assertEqual(self.ho.handle(line()), "ok")
        self.assertIn("PermissionError: errno 13, Permission denied", err.getvalue())
        self.assertNotIn("secret", err.getvalue())

    def test_a_corrupt_rate_file_is_reported_and_reset(self) -> None:
        state = Path(self.tmp.name) / "host-open" / "rate.json"
        state.parent.mkdir()
        state.write_text("{not json")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.ho.handle(line()), "ok")
        self.assertIn("unreadable", err.getvalue())

    def test_only_web_links_and_sane_requests_pass(self) -> None:
        bad = [
            b"not json\n",
            line(urls=["file:///etc/passwd"]),
            line(urls=["javascript:alert(1)"]),
            line(urls=["--remote-debugging-port=9222"]),
            line(urls=["https://a b"]),
            line(urls=["https://[::1"]),
            line(urls=["https://example.com:99999/"]),
            line(urls=[]),
            line(urls=["https://x/"] * (self.ho.MAX_URLS + 1)),
            line(seat="x\nforged log line"),
        ]
        for request in bad:
            with self.subTest(request=request[:60]):
                self.assertNotEqual(self.ho.handle(request), "ok")
        self.calls.assert_not_called()

    def test_the_hosts_own_networks_are_refused(self) -> None:
        for url in (
            "http://localhost:8200/ui/",
            "http://127.0.0.1/",
            "http://127.1/",
            "http://2130706433/",
            "http://0x7f.1/",
            "http://[::1]:8019/",
            "http://10.89.0.55:8019/gateway/",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://intranet/",
            "http://app.localhost/",
        ):
            with self.subTest(url=url):
                self.assertNotEqual(self.ho.handle(line(urls=[url])), "ok")
        self.calls.assert_not_called()

    def test_public_sites_and_seat_preview_ports_pass(self) -> None:
        for url in (
            "https://cafe.de/",
            "https://8.8.8.8/",
            "http://localhost:5050/",
            "http://127.0.0.1:5159/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.ho.handle(line(urls=[url])), "ok")

    def test_the_rate_limit_counts_links_not_requests(self) -> None:
        five = ["https://example.com/%d" % n for n in range(5)]
        for _ in range(self.ho.RATE_LINKS // 5):
            self.assertEqual(self.ho.handle(line(urls=five)), "ok")
        self.assertIn("rate limited", self.ho.handle(line()))


class WiringTest(unittest.TestCase):
    def test_every_seat_template_and_exedore_quadlet_mounts_the_socket_directory(self) -> None:
        seats = [
            ROOT / "ansible/roles/seats/templates/max.container.j2",
            ROOT / "ansible/roles/seats/templates/vertex.container.j2",
        ]
        for seat in seats:
            text = seat.read_text()
            with self.subTest(seat=seat.name):
                self.assertIn("Wants=host-open.socket", text)
                self.assertIn("\nVolume=%t/host-open:/run/host-open\n", text)

    def test_only_the_seats_uid_can_reach_the_socket(self) -> None:
        self.assertIn("SocketMode=0600", (ROOT / "tools/host-open/host-open.socket").read_text())

    def test_exedore_never_gets_host_open(self) -> None:
        # Exedore's seats are never smccarty on the desktops (seat-ssh), so
        # Exedore has no path to breetai's browser (Scott, 2026-12-20).
        for path in (ROOT / "deploy/exedore").rglob("*"):
            if path.is_file():
                with self.subTest(path=path.name):
                    self.assertNotIn("host-open", path.read_text())

    def test_every_host_renders_and_enables_the_socket(self) -> None:
        shared = (ROOT / "ansible/group_vars/agent_hosts/user_units.yml").read_text()
        self.assertIn("user_units_shared_sockets: [host-open]", shared)
        for name in (
            "host-open.socket",
            "host-open@.service",
            ".local/bin/host-open",
        ):
            self.assertIn(name, shared)
        tasks = (ROOT / "ansible/roles/user_units/tasks/main.yml").read_text()
        self.assertIn("sockets.target.wants/{{ item }}.socket", tasks)

    def test_the_tool_files_carry_no_jinja(self) -> None:
        # Ansible renders them as templates straight from tools/host-open.
        for path in (ROOT / "tools/host-open").iterdir():
            if path.is_file():
                text = path.read_text()
                with self.subTest(path=path.name):
                    for marker in ("{{", "{%", "{#"):
                        self.assertNotIn(marker, text)


if __name__ == "__main__":
    unittest.main()

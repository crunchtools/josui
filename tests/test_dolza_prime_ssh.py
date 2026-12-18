"""deploy/dolza: Prime's ssh goes direct to its four hosts, past the image's seat proxy (a2582)."""

from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
from pathlib import Path

DOLZA = Path(__file__).resolve().parent.parent / "deploy" / "dolza"
PRIME_CONFIG = DOLZA / "agents-ssh" / "josui-config"
SHARED_CONFIG = DOLZA / "agents-ssh" / "config"
HOSTS = ("gloval", "exedore", "dolza", "breetai")
INCLUDE = "/etc/josui-ssh/agents-config"
# The claude image's /etc/ssh/ssh_config.d/40-claude-seat-ssh.conf, as of 1.30.1.
SEAT_DROPIN = """\
Host gloval
    Port 22422
Host gloval exedore dolza breetai
    ProxyCommand /usr/libexec/claude-seat/ssh-connect-proxy %n %p
"""


class DolzaPrimeSshTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        shared = self.tmp / "agents-config"
        shared.write_text(SHARED_CONFIG.read_text())
        shared.chmod(0o600)
        prime = self.tmp / "config"
        prime.write_text(PRIME_CONFIG.read_text().replace(INCLUDE, str(shared)))
        dropin = self.tmp / "40-claude-seat-ssh.conf"
        dropin.write_text(SEAT_DROPIN)
        # ~/.ssh/config first, then the image's drop-in, as ssh reads them.
        self.top = self.tmp / "top"
        self.top.write_text(f"Include {prime}\nInclude {dropin}\n")

    def resolved(self, host: str) -> dict[str, str]:
        out = subprocess.run(
            ["ssh", "-G", "-F", str(self.top), host], capture_output=True, text=True, check=True
        ).stdout
        return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)

    def test_four_hosts_are_direct(self) -> None:
        for host in HOSTS:
            with self.subTest(host=host):
                self.assertNotIn("proxycommand", self.resolved(host))

    def test_shared_config_still_applies(self) -> None:
        shared = SHARED_CONFIG.read_text()
        for host in HOSTS:
            with self.subTest(host=host):
                block = re.search(rf"^Host {host}\n((?:  .*\n)+)", shared, re.M)
                assert block is not None
                want = dict(line.split() for line in block.group(1).splitlines())
                got = self.resolved(host)
                self.assertEqual(got["hostname"], want["HostName"])
                self.assertEqual(got["user"], want["User"])
                self.assertEqual(got["port"], want.get("Port", "22"))
                self.assertEqual(got["stricthostkeychecking"], "true")

    def test_unit_mounts_prime_config_and_shared_include(self) -> None:
        mounts = dict(
            (dst, src)
            for src, dst in re.findall(
                r"^Volume=(\S+):(\S+):ro,z$", (DOLZA / "josui.container").read_text(), re.M
            )
        )
        self.assertEqual(
            mounts["/etc/josui-ssh/config"], "%h/Projects/dolza-services/agents-ssh/josui-config"
        )
        self.assertEqual(mounts[INCLUDE], "%h/Projects/dolza-services/agents-ssh/config")


if __name__ == "__main__":
    unittest.main()

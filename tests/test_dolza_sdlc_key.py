"""deploy/dolza: Prime's sdlc mint key comes from srv-secrets, never a plaintext host file."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

DROPIN = Path(__file__).resolve().parent.parent / "deploy" / "dolza" / "josui.container.d" / "60-sdlc.conf"
UNIT = "srv-secrets@sdlc.service"


class DolzaSdlcKeyTest(unittest.TestCase):
    def test_mounts_the_delivered_copy_read_only(self) -> None:
        mounts = re.findall(r"^Volume=(\S+)$", DROPIN.read_text(), re.M)
        # Plain ro, no ,z: josui.container runs with SecurityLabelDisable=true.
        self.assertEqual(mounts, ["%t/srv-secrets/sdlc/openbao-mint:/run/secrets/sdlc-openbao-mint:ro"])

    def test_wants_and_orders_after_delivery(self) -> None:
        text = DROPIN.read_text()
        # Requires= would restart Prime whenever the key is re-delivered.
        self.assertNotRegex(text, r"(?m)^Requires=")
        self.assertRegex(text, rf"(?m)^Wants={re.escape(UNIT)}$")
        self.assertRegex(text, rf"(?m)^After={re.escape(UNIT)}$")

    def test_prime_runs_unlabelled(self) -> None:
        unit = (DROPIN.parent.parent / "josui.container").read_text()
        self.assertRegex(unit, r"(?m)^SecurityLabelDisable=true$")


if __name__ == "__main__":
    unittest.main()

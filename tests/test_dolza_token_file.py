"""deploy/dolza: Prime and Phone read the gateway token from one read-only file, never from josui.env."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

DOLZA = Path(__file__).resolve().parent.parent / "deploy" / "dolza"
UNITS = ("josui.container", "josui-phone.container")
TOKEN_HOST = "%t/srv-secrets/josui/trentina-token"


class DolzaTokenFileTest(unittest.TestCase):
    def test_token_file_is_the_read_only_mount(self) -> None:
        for unit in UNITS:
            text = (DOLZA / unit).read_text()
            with self.subTest(unit=unit):
                env = re.findall(r"^Environment=TRENTINA_MCP_TOKEN_FILE=(\S+)$", text, re.M)
                self.assertEqual(len(env), 1)
                mounts = re.findall(r"^Volume=(\S+):(\S+):(\S+)$", text, re.M)
                token = [(src, opts) for src, dst, opts in mounts if dst == env[0]]
                # Plain ro, no ,Z: both units share the file.
                self.assertEqual(token, [(TOKEN_HOST, "ro")])

    def test_no_inline_token(self) -> None:
        for unit in UNITS:
            text = (DOLZA / unit).read_text()
            with self.subTest(unit=unit):
                self.assertNotRegex(text, r"(?m)^Environment=TRENTINA_MCP_TOKEN=")
                self.assertNotRegex(text, r"(?m)^Secret=.*target=TRENTINA_MCP_TOKEN\b")


if __name__ == "__main__":
    unittest.main()

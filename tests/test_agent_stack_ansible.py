"""ansible/: every agent-stack image is pinned by digest, from one vars file, and no secret is templated."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ANSIBLE = Path(__file__).resolve().parent.parent / "ansible"
IMAGES = ANSIBLE / "group_vars/agent_hosts/images.yml"
SEATS = ANSIBLE / "group_vars/agent_hosts/seats.yml"
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


def templates() -> list[Path]:
    return sorted(ANSIBLE.glob("roles/*/templates/**/*.j2"))


class AgentStackAnsibleTest(unittest.TestCase):
    def test_backend_images_are_digest_pinned(self) -> None:
        pins = re.findall(r"^  (\w+): (\S+)$", IMAGES.read_text(), re.M)
        self.assertTrue(pins)
        for name, ref in pins:
            with self.subTest(image=name):
                self.assertRegex(ref, DIGEST)

    def test_seat_image_is_digest_pinned(self) -> None:
        ref = re.search(r"^seat_image: (\S+)$", SEATS.read_text(), re.M)
        assert ref is not None
        self.assertRegex(ref.group(1), DIGEST)

    def test_image_lines_come_from_vars(self) -> None:
        # A literal image in a template is a second source of truth: the two
        # hosts would only stay on the same image while someone remembered.
        for path in templates():
            for line in path.read_text().splitlines():
                if line.startswith("Image="):
                    with self.subTest(template=path.name):
                        self.assertRegex(line, r"^Image=\{\{ \w+(\.\w+)? \}\}$")

    def test_no_secret_values_in_templates(self) -> None:
        secret = re.compile(r"(TOKEN|KEY|SECRET|PASSWORD)=[^\s$%{]{16,}|BEGIN [A-Z ]*PRIVATE")
        for path in templates():
            with self.subTest(template=path.name):
                self.assertIsNone(secret.search(path.read_text()))

    def test_no_private_addresses_in_repo(self) -> None:
        # Private addresses live in each host's private.yml (constitution P3).
        # 10.89.0.0/24 is the podman bridge every container sees, not topology.
        private = re.compile(r"\b10\.(?!89\.0\.)\d{1,3}\.\d{1,3}\.\d{1,3}\b")
        for path in sorted(p for p in ANSIBLE.rglob("*") if p.is_file()):
            with self.subTest(file=str(path.relative_to(ANSIBLE))):
                self.assertIsNone(private.search(path.read_text()))


if __name__ == "__main__":
    unittest.main()

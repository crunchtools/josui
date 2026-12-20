"""ansible/: no conditional ends in a list-producing filter.

ansible-core 2.22 refuses a when: whose result is not a boolean ("Conditionals
must have a boolean result"). A list there used to pass as truthy; on Dolza it
aborted the play before the ~/Projects audit could run (a2630). There is no
ansible-core in the test image, so this reads the YAML as text.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ANSIBLE = Path(__file__).resolve().parent.parent / "ansible"
KEY = re.compile(r"^(\s*)(?:- )?(?:when|failed_when|changed_when|until):\s*(.*)$")
# Filters whose result is a list, a generator or a string, never a boolean.
NON_BOOL = re.compile(
    r"\|\s*(?:list|select|reject|selectattr|rejectattr|map|unique|flatten|sort|join|string)\b(?:\([^()]*\))?"
)
# What may follow such a filter and turn its result into a boolean: another
# filter or test, or a comparison. Anything else (the end, ")", and, or) means
# the list itself is the value.
DECIDED = re.compile(r"\s*(?:\||is\b|in\b|not in\b|==|!=|<|>)")
# The same, before the "(" of a group: `'a' in (x | list)` is a membership test.
OPERAND = re.compile(r"(?:\bin|==|!=|<|>)\s*$")


def group_start(expr: str, pos: int) -> int:
    """Index of the "(" that opens the group around pos, or -1 at top level."""
    depth = 0
    for i in range(pos - 1, -1, -1):
        depth += {")": 1, "(": -1}.get(expr[i], 0)
        if depth < 0:
            return i
    return -1


def block(lines: list[str], i: int, indent: int) -> tuple[list[str], int]:
    """The lines after i that are indented deeper than indent, and the next index."""
    out: list[str] = []
    while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
        out.append(lines[i].strip())
        i += 1
    return out, i


def conditionals(path: Path) -> list[tuple[int, str]]:
    """(line number, expression) for every conditional in a task file."""
    lines = path.read_text().splitlines()
    found: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        m = KEY.match(lines[i])
        start, i = i + 1, i + 1
        if not m:
            continue
        value = m.group(2).split(" #")[0].strip()
        if value in {"", ">", ">-", "|", "|-"}:
            body, i = block(lines, i, len(m.group(1)))
            if value:
                found.append((start, " ".join(body)))
            else:
                found += [(start, b[2:]) for b in body if b.startswith("- ")]
        else:
            found.append((start, value.strip("\"'")))
    return found


def undecided(expr: str) -> str | None:
    """The first list-producing filter in expr whose result is left as the value."""
    for m in NON_BOOL.finditer(expr):
        if DECIDED.match(expr[m.end() :]):
            continue
        start = group_start(expr, m.start())
        if start < 0 or not OPERAND.search(expr[:start]):
            return m.group(0)
    return None


class AnsibleConditionalsTest(unittest.TestCase):
    def test_conditionals_are_boolean(self) -> None:
        files = sorted(ANSIBLE.rglob("*.yml"))
        self.assertTrue(files)
        for path in files:
            for line, expr in conditionals(path):
                with self.subTest(file=f"{path.relative_to(ANSIBLE)}:{line}"):
                    self.assertIsNone(undecided(expr), expr)

    def test_the_check_catches_the_dolza_abort(self) -> None:
        bad = "not ansible_check_mode and (r | selectattr('changed') | map(attribute='d') | list)"
        self.assertEqual(undecided(bad), "| list")
        self.assertIsNone(undecided(bad[:-1] + " | length > 0)"))
        self.assertIsNone(undecided("x | select('match', 'y') | list | length > 0"))
        self.assertIsNone(undecided("'a' in (x | map(attribute='n') | list)"))


if __name__ == "__main__":
    unittest.main()

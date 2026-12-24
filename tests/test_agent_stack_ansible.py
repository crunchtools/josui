"""ansible/: every agent-stack image is pinned by digest, from one vars file, and no secret is templated."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ANSIBLE = Path(__file__).resolve().parent.parent / "ansible"
SITE = ANSIBLE / "site.yml"
PRIVATE_EXAMPLE = ANSIBLE / "private.yml.example"
BAO_FP = ANSIBLE / "roles/secrets_sync/files/bao_fp.sh"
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
        # Private addresses live in each host's private.yml (constitution P3),
        # the podman bridge's included.
        private = re.compile(r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
        for path in sorted(p for p in ANSIBLE.rglob("*") if p.is_file()):
            with self.subTest(file=str(path.relative_to(ANSIBLE))):
                self.assertIsNone(private.search(path.read_text()))

    def test_host_tools_are_copies_of_files_in_this_repo(self) -> None:
        # a2629: ~/Projects is writable by every seat, so the host runs copies.
        tools = (ANSIBLE / "host_vars/dolza/host_tools.yml").read_text()
        srcs = re.findall(r"src: (\S+?),", tools)
        self.assertIn("tools/seat-ssh/seat", srcs)
        self.assertIn("tools/pcloud-seats/pcloud-seats@.service", srcs)
        for src in srcs:
            with self.subTest(src=src):
                self.assertTrue((ANSIBLE.parent / src).is_file())
        links = re.search(r"links: \[([^\]]*)\]", tools)
        assert links is not None
        names = re.split(r",\s*", links.group(1))
        for name in ["v1", "v4", "m1", "m4", "x1", "x4", "prime"]:
            self.assertIn(name, names)
        role = (ANSIBLE / "roles/host_tools/tasks/main.yml").read_text()
        self.assertIn('src: "{{ role_path }}/../../../{{ item.src }}"', role)
        self.assertIn("ansible.builtin.assert", role)

    def test_host_tools_runs_last(self) -> None:
        roles = re.findall(r"^    - (\w+)$", SITE.read_text(), re.M)
        self.assertEqual(roles[-1], "host_tools")

    def test_no_repo_unit_runs_code_from_projects(self) -> None:
        units = [
            *ANSIBLE.parent.glob("tools/**/*.service"),
            *ANSIBLE.parent.glob("deploy/**/*.service"),
            *ANSIBLE.parent.glob("deploy/**/*.container"),
            *ANSIBLE.parent.glob("deploy/**/*.conf"),
            *templates(),
        ]
        exec_line = re.compile(r"^Exec\w*=.*(%h|/home/smccarty)/Projects/", re.M)
        for path in units:
            with self.subTest(file=str(path.relative_to(ANSIBLE.parent))):
                self.assertIsNone(exec_line.search(path.read_text()))

    def test_trentina_wg_key_comes_from_openbao_on_dolza_only(self) -> None:
        # a2664: Dolza's key moved to OpenBao; breetai still reads wg/certs.
        tpl = (ANSIBLE / "roles/backends/templates/trentina-wg.container.j2").read_text()
        gated = re.findall(r"\{% if trentina_wg_key_from_openbao %\}\n(.*?)\{% endif %\}", tpl, re.S)
        self.assertEqual(len(gated), 2)
        self.assertIn("Requires=srv-secrets@trentina-wg.service", gated[0])
        self.assertIn("Volume=%t/srv-secrets/trentina-wg:/etc/httpd/tls-key:ro,Z", gated[1])
        for host, value in [("dolza", "true"), ("breetai", "false")]:
            with self.subTest(host=host):
                backends = (ANSIBLE / f"host_vars/{host}/backends.yml").read_text()
                self.assertIn(f"\ntrentina_wg_key_from_openbao: {value}\n", backends)

    def test_dolza_seats_start_at_boot(self) -> None:
        seats = (ANSIBLE / "host_vars/dolza/seats.yml").read_text()
        self.assertIn("\nseat_instance_links: true\n", seats)

    def test_dolza_seat_credentials_come_from_srv_secrets(self) -> None:
        # a2662: Max seats' gatehouse.env and Vertex seats' ADC are delivered
        # to tmpfs from OpenBao, never mounted from a plaintext file on disk.
        seats = (ANSIBLE / "host_vars/dolza/seats.yml").read_text()
        self.assertIn(
            "Volume=%t/srv-secrets/gatehouse-dmax/gatehouse.env:/etc/josui/mcp-env/gatehouse.env:ro\n", seats
        )
        self.assertIn("Volume=%t/srv-secrets/gcloud-adc/adc.json:/etc/gcloud/adc.json:ro\n", seats)
        self.assertIn("Wants=srv-secrets@gatehouse-dmax.service\n", seats)
        self.assertIn("Wants=srv-secrets@gcloud-adc.service\n", seats)
        self.assertNotIn("Volume=%h/", seats)
        self.assertIn("ExecStartPre=/usr/bin/test -s %t/srv-secrets/gatehouse-dmax/gatehouse.env\n", seats)
        self.assertIn("ExecStartPre=/usr/bin/test -s %t/srv-secrets/gcloud-adc/adc.json\n", seats)
        vertex = (ANSIBLE / "roles/seats/templates/vertex.container.j2").read_text()
        self.assertNotIn("application_default_credentials", vertex)
        self.assertIn("{{ seat_vertex_adc_volume | trim }}\n", vertex)

    def test_every_seat_and_prime_mount_projects_at_the_host_path(self) -> None:
        # a2612: ~/Projects read-write at the host path, over the mountpoint
        # pcloud-seats keeps. Prime's drop-in is a copy of the seats', not rendered.
        seat = (ANSIBLE / "roles/seats/templates/dropins/pcloud.conf.j2").read_text()
        prime = (ANSIBLE.parent / "deploy/dolza/josui.container.d/pcloud.conf").read_text()
        self.assertEqual(seat, prime)
        self.assertIn("Volume=%h/Projects:/home/smccarty/Projects:rslave\n", seat)
        tasks = (ANSIBLE / "roles/seats/tasks/main.yml").read_text()
        lists = re.findall(r"dropins: \[([^\]]*)\]", tasks)
        self.assertEqual(len(lists), 2)
        for names in lists:
            self.assertIn("pcloud", re.split(r"[,\s]+", names))

    def test_private_vars_loaded_before_roles(self) -> None:
        site = SITE.read_text()
        self.assertIn("/.config/agent-stack/private.yml", site)
        self.assertIn('private: "{{ private_vars.content | b64decode | from_yaml }}"', site)
        self.assertLess(site.index("private_vars"), site.index("  roles:"))

    def test_private_example_documents_every_key_used(self) -> None:
        # A template naming a key the example lacks would render on no host
        # set up from the example; the run fails there instead of here.
        documented = set(re.findall(r"^(\w+):", PRIVATE_EXAMPLE.read_text(), re.M))
        used: set[str] = set()
        for path in templates():
            used |= set(re.findall(r"\bprivate\.(\w+)", path.read_text()))
        self.assertTrue(used)
        self.assertLessEqual(used, documented)


FAKE_CURL = """#!/bin/bash
# Login answers a token; a kv read writes FAKE_BODY to -o and prints FAKE_CODE.
out=
while [ $# -gt 0 ]; do
  case $1 in
    -o) out=$2; shift ;;
    */auth/approle/login) cat >/dev/null; echo '{"auth":{"client_token":"t"}}'; exit 0 ;;
  esac
  shift
done
printf '%s' "$FAKE_BODY" > "$out"
printf '%s' "$FAKE_CODE"
"""


class BaoFingerprintTest(unittest.TestCase):
    """bao_fp.sh: 200 is fingerprinted, 404 is MISSING, anything else stops the run."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        creds = root / ".config/openbao"
        creds.mkdir(parents=True)
        (creds / "tools.env").write_text(
            f"OPENBAO_PREFIX=test\nOPENBAO_CREDDIR={creds}\nOPENBAO_ADDR=https://bao.example\n"
        )
        (creds / "test-host.role_id").write_text("r\n")
        (creds / "test-host.secret_id").write_text("s\n")
        bindir = root / "bin"
        bindir.mkdir()
        (bindir / "curl").write_text(FAKE_CURL)
        (bindir / "curl").chmod(0o755)
        self.env = {
            **os.environ,
            "HOME": str(root),
            "XDG_RUNTIME_DIR": str(root),
            "PATH": f"{bindir}:{os.environ['PATH']}",
        }

    def run_fp(self, code: str, body: str = "") -> subprocess.CompletedProcess[str]:
        env = {**self.env, "FAKE_CODE": code, "FAKE_BODY": body}
        return subprocess.run(
            ["bash", str(BAO_FP), "svc/name.env"], env=env, capture_output=True, text=True, check=False
        )

    def test_found_secret_is_fingerprinted(self) -> None:
        result = self.run_fp("200", '{"data":{"data":{"b64":"c2VjcmV0"}}}')
        self.assertEqual(result.returncode, 0, result.stderr)
        fp = hashlib.sha256(b"secret").hexdigest()[:12]
        self.assertEqual(result.stdout, f"svc/name.env {fp}\n")
        self.assertNotIn("secret\n", result.stdout + result.stderr)

    def test_missing_secret_reads_missing(self) -> None:
        result = self.run_fp("404")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "svc/name.env MISSING\n")

    def test_other_status_stops_the_run(self) -> None:
        result = self.run_fp("403", '{"errors":["permission denied"]}')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("HTTP 403", result.stderr)


if __name__ == "__main__":
    unittest.main()

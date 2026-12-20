# Agent stack playbook

Dolza and Breetai run the same agent stack: the Trentina gateway, the MCP
backends, the worker seats, their quadlet drop-ins, the user units around them,
and the secrets OpenBao delivers into `/run/user/<uid>/srv-secrets`. This
playbook renders all of it from one template set, so the two hosts are
identical by construction and differ only where `host_vars/<host>/` says they
do. Dolza is the reference: its rendering reproduces its live files.

Before this, the hosts were kept the same by copying files over by hand, and on
2026-12-07 Breetai was found running an older mcp-atlassian image, a different
Atlassian token, and missing the `PYTHONHASHSEED` drop-in. `DRIFT-2026-12-07.md`
records everything that differed that day.

## Run

From a Dolza admin seat (hosts resolve through its `~/.ssh/config`):

```bash
cd ansible
ansible-playbook site.yml --check --diff        # what would change, both hosts
ansible-playbook site.yml --diff -l breetai     # apply one host
ansible-playbook site.yml --check --diff        # must now report changed=0
```

An apply first tars `~/.config/containers/systemd` and `~/.config/systemd/user`
into `~/.backups/agent-stack-<timestamp>.tar.gz` on each host.

## What it owns

| Role | Owns |
|---|---|
| `backends` | gateway, gateway WireGuard edge, OpenBao and MCP backend quadlets and drop-ins; images pinned by digest in `group_vars/agent_hosts/images.yml` |
| `seats` | max and vertex seat templates and drop-ins, instance enablement |
| `user_units` | `srv-secrets@` delivery, writeback, and the agent-stack timers |
| `secrets_sync` | shared backend credentials: Breetai's OpenBao kv is set to Dolza's, compared by sha256 fingerprint only |
| `host_tools` | host-run tools from `tools/` installed as copies under `~/.local`, then an audit that nothing host-run resolves under `~/Projects` (writable by every seat) |

Not owned, on purpose: seat network fences (`60-seat-fence.conf`,
`seat-fence-push`), the gateway's `profiles.yaml` (it carries defense policy),
and host-only services such as pCloud, VPN and voice.

## Restarts

A changed backend unit is restarted by the run. The gateway, OpenBao and every
seat are held (`hold_restart`): restarting them drops live sessions or every
MCP client, so their new files wait for an operator restart.

## Changing the stack

Edit a template or a var here, run `--check --diff` against both hosts, then
apply. Never edit a managed unit on a host by hand: the next run reverts it. To
bump an image, change its digest in `images.yml`; both hosts move together.

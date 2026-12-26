# Dolza: the agents pod

Copies of the live quadlets in `~/.config/containers/systemd/` on Dolza that
the agent-stack playbook does not render: `agents.pod`, `josui.container` and
its drop-ins. When one changes, update the copy here too. The seats
(`vertex@`, `dmax@` and their drop-ins), the gateway and the MCP backends are
rendered by `ansible/` from the templates Breetai shares; change those there.
The notes below explain all of them.

- `agents.pod`: one pod holding Josui Prime and the Vertex workers. Claude Code
  finds its peers through `<pid>.json` files in `~/.claude/sessions` and
  messages them over sockets in `$XDG_RUNTIME_DIR/cc-socks`. Three things
  follow from that:
  - The members share one PID namespace. With separate namespaces every
    container's Claude is pid 1, and they overwrite one another's `1.json`.
  - `~/.srv/agents/sessions` and `~/.srv/agents/run/cc-socks` are bind-mounted
    into every member at the same paths, along with `/etc/machine-id`.
  - The pod's `ExecStartPre` clears both directories, because pids start again
    from 1 when the pod does.
- `josui.container`: Josui Prime, a worker (`JOSUI_MODE=worker`) with no
  Matrix homeserver, so its one conversation runs in plain tmux session `dev`,
  reached by Remote Control and voice. Prime never texts. Attach with
  `podman exec -it josui tmux attach -t dev`. It runs sdlc like a
  seat (Scott 2026-11-28), so it carries the Vertex workers' nested-podman
  flags and runs with its SELinux label disabled. There is no container socket
  in it (constitution). Prime directs
  the workers by message, and systemd keeps them running. Its ssh config is
  its own, `agents-ssh/josui-config` (copy it to
  `~/.srv/agents-ssh/` before restarting): direct to the
  four hosts rather than through the gateway proxy the image gives every seat,
  with the seats' shared `config` included for everything else (a2582).
- `josui-phone.container`: Josui Phone, the separate session Scott texts (RCS
  through Matrix). It has the same identity and home as Prime but its own
  conversation, and it shares Prime's network namespace so the gateway gives it
  the josui profile and its Matrix route. Having the homeserver, it runs under
  `claude-supervisor`; attach with
  `podman exec -it josui-phone claude-supervisor attach --rw` from outside tmux.
- `vertex@.container`: Vertex worker N (`vertex@1` … `vertex@4`). Attach with
  `podman exec -it vertexN tmux attach -t dev`. It needs
  `~/.srv/vertexN/data/state/.claude` to exist and be owned by the host user
  before its first start. Otherwise podman creates that directory as root when
  it mounts the sessions directory inside it.
  Its Vertex AI login is a copy of Scott's ADC in OpenBao
  `kv dolza/gcloud-adc/adc.json`, delivered by `srv-secrets@gcloud-adc` and
  mounted at `/etc/gcloud/adc.json` (a2662). Scott's own gcloud keeps its local
  `~/.config/gcloud/application_default_credentials.json`; the seats never
  read it. When the ADC expires, Scott logs in again and pushes the new file
  into the vault with one command on Dolza:

      gcloud auth application-default login && ~/.srv/openbao/config/baoctl openbao-set-key gcloud-adc adc.json - /dev/stdin < ~/.config/gcloud/application_default_credentials.json && systemctl --user restart srv-secrets@gcloud-adc

  It prints only hashes and lengths, and refuses a value identical to the
  stored one. A running seat keeps the file it started with (the re-delivery
  replaces it, and the seat's bind mount holds the old one), so restart each
  Vertex seat when it is idle: `systemctl --user restart vertex@N`.
- `dmax@.container`: Max worker N (`dmax@1` … `dmax@4`, named `Dolza N - Max`).
  The same worker as Vertex, plus `JOSUI_RC=1`, which puts its conversation on
  Remote Control too. Attach with `podman exec -it dmaxN tmux attach -t dev`. It needs
  `~/.srv/dmaxN/data/state/.claude` to exist and be owned by the
  host user before its first start, for the same reason as Vertex.
  Its `gatehouse.env` comes from OpenBao `kv dolza/gatehouse-dmax/gatehouse.env`
  through `srv-secrets@gatehouse-dmax`, at the same mountpoint as Vertex's
  (a2662); the old plaintext `~/.srv/agents/gatehouse-dmax.env` is unused.
- `trentina.container`: Dolza's own gateway, which every member reaches as
  `trentina` on the `crunchtools` network. Its address is pinned
  (`ip=10.89.0.55`) because `gatehouse.env` names it as a literal
  (crunchtools/claude#89), and an address that moves on a gateway restart
  breaks every seat's pre-push Gatehouse. The network was created by hand, not
  by a quadlet, so its dynamic range lives in podman's
  `~/.local/share/containers/storage/networks/crunchtools.json`:
  `lease_range` 10.89.0.100-10.89.0.254. Pinned addresses (.20, .55) sit below
  it, so no other container can be handed one. Recreating the network must keep
  it (`podman network create --ip-range 10.89.0.100-10.89.0.254 ...`). Its
  `profiles.yaml` is live state the gateway's config tool rewrites, so it is
  not copied here. The seats' own profile, `dolza-vertex`, holds no
  `openrouter-gatehouse` key: a Vertex seat holds Red Hat content, and with
  that key its token would carry anything on the seat to OpenRouter.
- `vertex@.container.d/gatehouse.conf`: the Vertex seats' `gatehouse.env`,
  Gatehouse's own gateway token (profile `dolza-gatehouse`) instead of the
  seat's. That profile has no tools, no `git` route and no `/proxy/llm` route;
  its one way out is the guarded egress route
  `/proxy/http/openrouter-gatehouse`, under block, with a semantic request
  guard that refuses Red Hat content. The token is a file any process on the
  seat can read, so it is not a boundary by itself; the gateway guard is.
  Delivered from OpenBao `kv dolza/gatehouse-vertex/gatehouse.env` by
  `srv-secrets@gatehouse-vertex`, mounted at `/etc/josui/mcp-env/gatehouse.env`
  (developer-entrypoint prefers a mounted file); the mountpoint
  `~/.srv/agents/developer-identity/mcp-env` must exist,
  empty. Known gap (a813): Trentina 6.25.0's L2 classifier flags Gatehouse's
  own review prompts, so under block this route currently refuses every
  review and Vertex-seat pushes stop at the Gatehouse gate.
- `pcloud.conf`, with `tools/pcloud-seats/pcloud-seats@.service` (user unit,
  `~/.config/systemd/user/`, installed with its script by the Ansible
  `host_tools` role, enabled as `pcloud-seats@Downloads`, `pcloud-seats@Documents` and
  `pcloud-seats@Autosync-Screenshots`), the drop-in on each container: those three pCloud folders, live,
  at their host paths plus `~/Downloads`, `~/Documents` and
  `~/Pictures/Screenshots` inside every seat; nothing else of the drive.
  bindfs exports them read-write, but every container mounts the tree
  read-only (`:ro`), so the seats can read them and not change them.
  pCloud's own FUSE mount has no `allow_other`, so bindfs re-exports each
  folder with it; root steps on the host:
  `user_allow_other` in `/etc/fuse.conf`, `setsebool -P virt_use_fusefs on`,
  and the `bindfs` package. The seats bind the plain directory
  `~/.pcloud-seats` (the bindfs mounts inside it) with `rslave`, which is what
  lets a bindfs restart reach running seats: a bind of the FUSE mount itself
  goes dead when bindfs does. bindfs does not exit when pCloud quits or
  restarts under it, so the script watches pCloud's mount and exits for a
  rebind when it goes away or changes device.
  The same drop-in binds `~/Projects` read-write over the empty
  `~/.pcloud-seats/Projects`, so Prime and every seat see
  `/home/smccarty/Projects` at the host path (a2612). Every seat can write it,
  so nothing the host runs may execute from it: the `host_tools` role installs
  copies under `~/.local` and its audit fails while anything resolves there.
- `60-sdlc.conf` (josui only): mounts the sdlc mint key from OpenBao
  `kv dolza/sdlc/openbao-mint`, delivered by `srv-secrets@sdlc` (a2730), at
  `/run/secrets/sdlc-openbao-mint`, so Prime runs `sdlc release` itself
  (Scott, 2026-12-25). Nothing reads a plaintext copy on the host; the old
  file waits in `~/.backups` until Scott deletes it. Prime's own `~/.config/sdlc/hosts.toml` lives in its
  home and is the host's copy with `openbao = "/run/secrets/sdlc-openbao-mint"`. A clone whose origin
  is the gateway's git proxy URL stops `sdlc` at identify; set origin to
  `https://github.com/<owner>/<repo>` and the gateway's `insteadOf` still
  proxies it.

Start the pod before its members. Starting a member with the pod down fails as
a dependency.

## mcp-jira

mcp-jira runs with `PYTHONHASHSEED=0`, the same drop-in Breetai carries
(a2472), rendered by `ansible/`. mcp-atlassian builds the `fields` default of
`jira_get_issue`, `jira_search`, `jira_get_board_issues` and
`jira_get_sprint_issues` from a Python `set`; an image that joins it unsorted
serves a reordered default on every start, and Trentina holds all four as
changed tools until an operator re-approves them. Dolza's current image already
sorts the set, so here the seed is a guard against pulling one that does not,
until the upstream fix (a2473) ships everywhere.

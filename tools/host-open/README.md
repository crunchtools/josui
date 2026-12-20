# host-open

`xdg-open` for seats. An agent in a seat (Claude, Codex, Antigravity,
OpenClaw, Hermes) runs `xdg-open URL`, `sensible-browser` or `$BROWSER`, and the
page opens in Chrome on the machine Scott is at, already logged in. The seat
gets no browser, no display and no network route for it (Scott, 2026-12-20).

```
seat: xdg-open (crunchtools/claude)
  -> /run/host-open/host-open.sock        bind-mounted by the seat's quadlet
host: host-open.socket -> host-open serve
  HOST_OPEN_TARGET=local    google-chrome-stable --new-window -- URL...
  HOST_OPEN_TARGET=breetai  ssh breetai (forced command: host-open receive)
```

Breetai opens locally. Dolza and Exedore forward to breetai. To move where a
host's links land, change `HOST_OPEN_TARGET` in `~/.config/host-open/env`
(`host_open_target` in its Ansible host_vars).

Only the seats' uid can reach the socket (0600; on Exedore, each seat's mapped
uid gets an ACL entry through a drop-in). Any public http or https link is allowed. What guards it: no other scheme,
no loopback, private, link-local or single-label host (a seat-preview port
on localhost, 5000-5159, is the one exception), nothing
that could read as a browser flag, 20 links per call and 30 a minute per
opening host, a desktop notification naming the seat, and one journal line per
link, scheme and host only (`journalctl --user -t host-open` or `-u 'host-open@*'`).

## Install

**Dolza and breetai** (rootless, user units): the agent-stack playbook renders
the script to `~/.local/bin/host-open`, the two units, `~/.config/host-open/env`,
and the `sockets.target.wants` link. The seat templates already mount
`%t/host-open` and want the socket. Seats pick up the mount on their next
restart, which the playbook holds for an operator.

**Exedore** (root, hand-written quadlets): as root,

```
install -D -m 0755 tools/host-open/host-open /root/.local/bin/host-open
install -m 0644 tools/host-open/host-open.socket tools/host-open/host-open@.service /etc/systemd/system/
install -D -m 0644 deploy/exedore/host-open.socket.d/seats.conf /etc/systemd/system/host-open.socket.d/seats.conf
install -D -m 0600 /dev/stdin /root/.config/host-open/env <<'EOF'
HOST_OPEN_TARGET=breetai
HOST_OPEN_SSH_KEY=/root/.ssh/host-open
EOF
systemctl daemon-reload && systemctl enable --now host-open.socket
```

then copy `deploy/exedore/max*.container` and restart the seats.

**Forwarding to breetai.** Each forwarding host gets its own key, and
breetai's `~smccarty/.ssh/authorized_keys` takes it with a forced command, so
the key can do nothing but hand over one request:

```
command="$HOME/.local/bin/host-open receive",restrict ssh-ed25519 AAAA... host-open-dolza
```

Breetai's sshd must accept those hosts on the WireGuard address. On
2026-12-14 a seat on breetai found port 22 there refused.

## Check it

From a seat: `xdg-open https://example.com/` exits 0 and a window opens on
breetai. Exit 3 means the seat has no socket (not restarted since the mount
went in, or `host-open.socket` is down); exit 4 prints the reason, such as
the target refusing or the rate limit.

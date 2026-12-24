# host-open

`xdg-open` for seats. An agent in a seat (Claude, Codex, Antigravity,
OpenClaw, Hermes) runs `xdg-open URL`, `sensible-browser` or `$BROWSER`, and the
page opens in Chrome on the desktop the seat runs on, already logged in. The
seat gets no browser, no display and no network route for it (Scott,
2026-12-20).

```
seat: xdg-open (crunchtools/claude)
  -> /run/host-open/host-open.sock        bind-mounted by the seat's quadlet
host: host-open.socket -> host-open serve
  google-chrome-stable --new-window -- URL...
```

Scott sits at Dolza and breetai, the only two desktops, so each opens its own
seats' links and nothing is forwarded. Exedore never runs host-open: it is no
desktop, and its seats are never smccarty on the desktops (seat-ssh). Their
xdg-open finds no socket, prints the links and exits 3.

Only the seats' uid can reach the socket (0600; the seats run keep-id as the
host user). Any public http or https link is allowed. What guards it: no other
scheme, no loopback, private, link-local or single-label host (a seat-preview
port on localhost, 5000-5159, is the one exception), nothing that could read
as a browser flag, 20 links per call and 30 a minute per desktop, a desktop
notification naming the seat, and one journal line per link, scheme and host
only (`journalctl --user -u 'host-open@*'`).

## Install

The agent-stack playbook renders the script to `~/.local/bin/host-open`, the
two units, and the `sockets.target.wants` link on Dolza and breetai. The seat
templates mount `%t/host-open` and want the socket. Seats pick up the mount on
their next restart, which the playbook holds for an operator.

## Check it

From a seat: `xdg-open https://example.com/` exits 0 and a window opens on
that desktop. Exit 3 means the seat has no socket (not restarted since the
mount went in, or `host-open.socket` is down); exit 4 prints the reason, such
as the rate limit.

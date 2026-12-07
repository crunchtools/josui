# Breetai

Breetai's agent stack (gateway, MCP backends, OpenBao, seats and their
drop-ins) is rendered by the playbook in `ansible/`, from the same templates as
Dolza's. The hand-copied units that used to live here are gone: change a
template or `ansible/host_vars/breetai/`, then run the playbook.

Two decisions those templates carry, kept here for their reasons:

- The gateway's address on the `crunchtools` network is pinned to `10.89.0.55`
  (a868, matching Dolza). The vertex seats reach it as `http://trentina:8019`,
  and `developer-entrypoint` writes the resolved address into `gatehouse.env`
  once at start (developer#89); unpinned, every gateway restart left each
  seat's Gatehouse pointing at the old address. `10.89.0.55` must be free when
  the gateway starts, or it fails rather than taking another address.
- mcp-jira runs with `PYTHONHASHSEED=0` (a2472). mcp-atlassian built the
  `fields` default of four Jira read tools by joining a Python `set`, so every
  start reordered it, Trentina's tool pins saw four changed tools, and the
  seats lost every Jira read until an operator re-approved them. With the seed
  fixed the definitions are byte-identical across restarts.

# pcloud-sync: Dolza's ~/Projects and ~/.srv backup

The one-way backup of `~/Projects` to
`pcloud:Backups/Servers/<fqdn>/Projects`, and of the host's service state
`~/.srv` to `pcloud:Backups/Servers/<fqdn>/srv` (the host's `hostname -f`), run by
`pcloud-sync.timer` in the user systemd. These are the source copies.
Install them on Dolza by hand:

    install -m 0755 pcloud-sync ~/.local/bin/pcloud-sync
    install -m 0644 filter.txt ~/.config/rclone/filter.txt
    install -m 0644 srv-filter.txt ~/.config/rclone/srv-filter.txt

The Exedore cold copy mirrors this backup onto the on-site disk, so anything
that gets past `filter.txt` (and, for `~/.srv`, `srv-filter.txt`) takes up space twice. Keep rebuildable trees
(container stores, virtualenvs, scratch `tmp/`) and seat state out of it.
Breetai runs its own copy of this sync and doesn't pick up changes made here.

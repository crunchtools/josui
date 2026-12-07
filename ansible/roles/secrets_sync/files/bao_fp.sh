#!/bin/bash
# bao_fp.sh svc/name ... : print "svc/name <sha256[:12] of the decoded value>"
# using this host's read-only AppRole. Never prints a value.
set -euo pipefail
. "$HOME/.config/openbao/tools.env"
CA=${OPENBAO_CA:-$OPENBAO_CREDDIR/tls/ca.pem}
role=${OPENBAO_PREFIX}-host
tok=$(jq -n --rawfile r "$OPENBAO_CREDDIR/$role.role_id" --rawfile s "$OPENBAO_CREDDIR/$role.secret_id" \
        '{role_id:($r|sub("\\s+$";"")), secret_id:($s|sub("\\s+$";""))}' \
      | curl -sS --cacert "$CA" --max-time 30 -X PUT --data-binary @- "$OPENBAO_ADDR/v1/auth/approle/login" \
      | jq -r '.auth.client_token // empty')
[ -n "$tok" ] || { echo "login failed as $role" >&2; exit 1; }
cfg=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/.fp.XXXXXX"); trap 'rm -f "$cfg"' EXIT
printf 'header = "X-Vault-Token: %s"\n' "$tok" > "$cfg"
for p in "$@"; do
  b64=$(curl -sS --cacert "$CA" --max-time 30 -K "$cfg" "$OPENBAO_ADDR/v1/kv/data/$OPENBAO_PREFIX/$p" | jq -r '.data.data.b64 // empty')
  if [ -n "$b64" ]; then fp=$(printf '%s' "$b64" | base64 -d | sha256sum | cut -c1-12); else fp=MISSING; fi
  echo "$p $fp"
done

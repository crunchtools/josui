#!/bin/bash
# bao_get.sh svc/name : print the stored b64 body of one secret (host AppRole,
# read-only). Output is a secret: the caller must register it with no_log.
set -euo pipefail
. "$HOME/.config/openbao/tools.env"
CA=${OPENBAO_CA:-$OPENBAO_CREDDIR/tls/ca.pem}
role=${OPENBAO_PREFIX}-host
tok=$(jq -n --rawfile r "$OPENBAO_CREDDIR/$role.role_id" --rawfile s "$OPENBAO_CREDDIR/$role.secret_id" \
        '{role_id:($r|sub("\\s+$";"")), secret_id:($s|sub("\\s+$";""))}' \
      | curl -sS --cacert "$CA" --max-time 30 -X PUT --data-binary @- "$OPENBAO_ADDR/v1/auth/approle/login" \
      | jq -r '.auth.client_token // empty')
[ -n "$tok" ] || { echo "login failed as $role" >&2; exit 1; }
cfg=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/.get.XXXXXX"); trap 'rm -f "$cfg"' EXIT
printf 'header = "X-Vault-Token: %s"\n' "$tok" > "$cfg"
b64=$(curl -sS --fail --cacert "$CA" --max-time 30 -K "$cfg" "$OPENBAO_ADDR/v1/kv/data/$OPENBAO_PREFIX/$1" | jq -r '.data.data.b64 // empty')
[ -n "$b64" ] || { echo "no such secret $1" >&2; exit 1; }
printf '%s' "$b64"

#!/bin/bash
# bao_put.sh [svc/name] : path via $BAO_PUT_PATH (shell-module use) or $1; stdin is the b64 body to store (as srv-secrets-edit
# does: {data:{b64}}). Uses this host's operator AppRole. Prints only the HTTP
# code and the fingerprint read back.
set -euo pipefail
. "$HOME/.config/openbao/tools.env"
CA=${OPENBAO_CA:-$OPENBAO_CREDDIR/tls/ca.pem}
role=${OPENBAO_PREFIX}-operator
P=${BAO_PUT_PATH:-${1:?path}}
umask 077
W=$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/.put.XXXXXX"); trap 'shred -u "$W"/* 2>/dev/null; rm -rf "$W"' EXIT
cat > "$W/b64"; [ -s "$W/b64" ] || { echo "empty value refused" >&2; exit 1; }
base64 -d < "$W/b64" > "$W/plain" || { echo "not valid base64" >&2; exit 1; }
[ -s "$W/plain" ] || { echo "empty value refused" >&2; exit 1; }
tok=$(jq -n --rawfile r "$OPENBAO_CREDDIR/$role.role_id" --rawfile s "$OPENBAO_CREDDIR/$role.secret_id" \
        '{role_id:($r|sub("\\s+$";"")), secret_id:($s|sub("\\s+$";""))}' \
      | curl -sS --cacert "$CA" --max-time 30 -X PUT --data-binary @- "$OPENBAO_ADDR/v1/auth/approle/login" \
      | jq -r '.auth.client_token // empty')
[ -n "$tok" ] || { echo "login failed as $role" >&2; exit 1; }
printf 'header = "X-Vault-Token: %s"\n' "$tok" > "$W/cfg"
jq -n --rawfile v "$W/b64" '{data:{b64:($v|rtrimstr("\n"))}}' > "$W/body.json"
code=$(curl -sS --fail --cacert "$CA" --max-time 30 -K "$W/cfg" -o /dev/null -w '%{http_code}' -X POST --data-binary @"$W/body.json" "$OPENBAO_ADDR/v1/kv/data/$OPENBAO_PREFIX/$P")
case $code in 200|204) ;; *) echo "write HTTP $code" >&2; exit 1 ;; esac
rb=$(curl -sS --fail --cacert "$CA" --max-time 30 -K "$W/cfg" "$OPENBAO_ADDR/v1/kv/data/$OPENBAO_PREFIX/$P" | jq -r '.data.data.b64 // empty' | base64 -d | sha256sum | cut -c1-12)
want=$(sha256sum < "$W/plain" | cut -c1-12)
[ "$rb" = "$want" ] || { echo "readback mismatch $rb != $want" >&2; exit 1; }
echo "wrote $P HTTP $code fp $rb"

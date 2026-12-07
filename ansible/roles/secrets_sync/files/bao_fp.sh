#!/bin/bash
# bao_fp.sh svc/name ... : print "svc/name <sha256[:12] of the decoded value>"
# using this host's read-only AppRole. Never prints a value.
set -euo pipefail
umask 077
. "$HOME/.config/openbao/tools.env"
CA=${OPENBAO_CA:-$OPENBAO_CREDDIR/tls/ca.pem}
role=${OPENBAO_PREFIX}-host
tok=$(jq -n --rawfile r "$OPENBAO_CREDDIR/$role.role_id" --rawfile s "$OPENBAO_CREDDIR/$role.secret_id" \
        '{role_id:($r|sub("\\s+$";"")), secret_id:($s|sub("\\s+$";""))}' \
      | curl -sS --cacert "$CA" --max-time 30 -X PUT --data-binary @- "$OPENBAO_ADDR/v1/auth/approle/login" \
      | jq -r '.auth.client_token // empty')
[ -n "$tok" ] || { echo "login failed as $role" >&2; exit 1; }
cfg=$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/.fp.XXXXXX"); trap 'rm -f "$cfg" "$cfg.body"' EXIT
printf 'header = "X-Vault-Token: %s"\n' "$tok" > "$cfg"
for p in "$@"; do
  # Only a 404 is a missing secret; any other failure (403 on a policy change,
  # 5xx, a sealed store) must stop the run, not read as drift.
  code=$(curl -sS --cacert "$CA" --max-time 30 -K "$cfg" -o "$cfg.body" -w '%{http_code}' "$OPENBAO_ADDR/v1/kv/data/$OPENBAO_PREFIX/$p")
  case $code in
    200) fp=$(jq -r '.data.data.b64 // empty' "$cfg.body" | base64 -d | sha256sum | cut -c1-12) ;;
    404) fp=MISSING ;;
    *) echo "reading $p as $role: HTTP $code" >&2; exit 1 ;;
  esac
  echo "$p $fp"
done

#!/bin/bash
# usage: sign-templates.sh <nuclei binary> <output directory>
# Signs a copy of templates/ with NUCLEI_USER_CERTIFICATE and NUCLEI_USER_PRIVATE_KEY, checks that
# nuclei accepts every signature, and packs the result with its public certificate and checksum.
set -euo pipefail

nuclei=$1
out=$(mkdir -p "$2" && cd "$2" && pwd)
: "${NUCLEI_USER_CERTIFICATE:?}" "${NUCLEI_USER_PRIVATE_KEY:?}"
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cp -r "$root/templates" "$work/templates"
HOME="$work/home" "$nuclei" -duc -sign -t "$work/templates" </dev/null >/dev/null

total=$(find "$work/templates" -name '*.yaml' | wc -l)
signed=$(grep -rl --include='*.yaml' '^# digest:' "$work/templates" | wc -l)
if [ "$total" -eq 0 ] || [ "$signed" -ne "$total" ]; then
  echo "only $signed of $total templates were signed" >&2
  grep -rL --include='*.yaml' '^# digest:' "$work/templates" | sed "s|$work/||" >&2
  exit 1
fi

listed=$(HOME="$work/home" "$nuclei" -duc -dut -tl -silent -t "$work/templates" </dev/null 2>/dev/null | grep -c '\.yaml$' || true)
if [ "$listed" -ne "$total" ]; then
  echo "nuclei accepts $listed of $total signatures" >&2
  exit 1
fi

# The same commit gives the same archive.
tar -C "$work" --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - templates |
  gzip -n >"$out/signed-templates.tar.gz"
if [ -e "$NUCLEI_USER_CERTIFICATE" ]; then
  cp "$NUCLEI_USER_CERTIFICATE" "$out/nuclei-user.crt"
else
  printf '%s\n' "$NUCLEI_USER_CERTIFICATE" >"$out/nuclei-user.crt"
fi
(cd "$out" && sha256sum signed-templates.tar.gz nuclei-user.crt >SHA256SUMS)
echo "signed $total templates"

#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
project="$tmp/project"
mkdir -p "$project/scripts"
cp "$ROOT_DIR/install.sh" "$project/install.sh"
cp "$ROOT_DIR/scripts/join-worker.sh" "$ROOT_DIR/scripts/verify.sh" "$project/scripts/"
cat > "$project/scripts/common.sh" <<'EOF'
require_root() { :; }
load_config() { printf '%s\n' "$1" > "$TEST_CAPTURE"; exit 0; }
EOF
touch "$tmp/token"
export TEST_CAPTURE="$tmp/capture"

for script in install.sh scripts/verify.sh; do
    (cd "$tmp" && bash "$project/$script")
    [[ $(<"$TEST_CAPTURE") == "$project/config.env" ]]
done
(cd "$tmp" && bash "$project/scripts/join-worker.sh" "$tmp/token")
[[ $(<"$TEST_CAPTURE") == "$project/config.env" ]]

echo "Script path checks passed."

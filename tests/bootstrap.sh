#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/fixture" "$tmp/work space" "$tmp/direct"

cat > "$tmp/bin/curl" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
output=""
url=""
while [[ $# -gt 0 ]]; do
    case $1 in
        --output) output=$2; shift 2 ;;
        https://*) url=$1; shift ;;
        *) shift ;;
    esac
done
[[ $url == "https://github.com/CEnroth/k0s-cilium-longhorn-argocd/archive/${EXPECTED_COMMIT}.tar.gz" ]]
[[ ${CURL_FAIL:-0} == 0 ]]
cp "$FIXTURE_ARCHIVE" "$output"
EOF
chmod +x "$tmp/bin/curl"
cat > "$tmp/fixture/install.sh" <<'EOF'
#!/usr/bin/env bash
printf 'installed\n' > "$INSTALL_MARKER"
exit "${INSTALL_EXIT:-0}"
EOF
printf 'CLUSTER_MODE="single"\n' > "$tmp/fixture/config.env.example"
tar -czf "$tmp/source.tar.gz" -C "$tmp" fixture
export PATH="$tmp/bin:$PATH"
export FIXTURE_ARCHIVE="$tmp/source.tar.gz"
export INSTALL_MARKER="$tmp/installed"

commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
export EXPECTED_COMMIT="$commit"
if bash "$ROOT_DIR/bootstrap.sh" main --prepare-only >/dev/null 2>&1; then
    echo "A branch name was accepted instead of a commit ID." >&2
    exit 1
fi

(cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only)
prepared="$tmp/work space/k0s-platform-$commit"
[[ -f $prepared/install.sh && -f $prepared/config.env && ! -e $INSTALL_MARKER ]]
cmp -s "$prepared/config.env" "$prepared/config.env.example"
printf 'custom configuration\n' > "$prepared/config.env"
if (cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only >/dev/null 2>&1); then
    echo "An existing installation directory was overwritten." >&2
    exit 1
fi
[[ $(<"$prepared/config.env") == 'custom configuration' ]]

export EXPECTED_COMMIT=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
if (cd "$tmp/work space" && CURL_FAIL=1 bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT" --prepare-only >/dev/null 2>&1); then
    echo "A failed download was accepted." >&2
    exit 1
fi
[[ ! -e "$tmp/work space/k0s-platform-$EXPECTED_COMMIT" ]]
[[ -z $(find "$tmp/work space" -maxdepth 1 -name '.k0s-bootstrap.*' -print) ]]

printf 'unexpected configuration\n' > "$tmp/fixture/config.env"
tar -czf "$tmp/unsafe.tar.gz" -C "$tmp" fixture
export FIXTURE_ARCHIVE="$tmp/unsafe.tar.gz"
export EXPECTED_COMMIT=dddddddddddddddddddddddddddddddddddddddd
if (cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT" --prepare-only >/dev/null 2>&1); then
    echo "An archive containing config.env was accepted." >&2
    exit 1
fi
[[ ! -e "$tmp/work space/k0s-platform-$EXPECTED_COMMIT" ]]
export FIXTURE_ARCHIVE="$tmp/source.tar.gz"

if [[ $EUID -eq 0 ]]; then
    export EXPECTED_COMMIT=cccccccccccccccccccccccccccccccccccccccc
    (cd "$tmp/direct" && bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT")
    [[ $(<"$INSTALL_MARKER") == installed ]]
    export EXPECTED_COMMIT=eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee
    if (cd "$tmp/direct" && INSTALL_EXIT=23 bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT" >/dev/null 2>&1); then
        echo "An installer failure was reported as success." >&2
        exit 1
    else
        [[ $? -eq 23 ]] || { echo "The installer exit code was not propagated." >&2; exit 1; }
    fi
    [[ -f "$tmp/direct/k0s-platform-$EXPECTED_COMMIT/install.sh" ]]
else
    echo "Skipping direct-install test: root is required."
fi

echo "Bootstrap checks passed."

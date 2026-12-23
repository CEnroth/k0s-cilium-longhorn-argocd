#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/fixture" "$tmp/work space" "$tmp/integrity"

cat > "$tmp/bin/git" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
[[ $1 == -C ]] || exit 2
shift 2
if [[ $1 == -c ]]; then
    shift 2
fi
command=$1
shift
case $command in
    init)
        exit 0
        ;;
    fetch)
        [[ $1 == --quiet && $2 == --no-tags && $3 == --depth=1 ]]
        url=${@: -2:1}
        commit=${@: -1}
        [[ $url == "https://github.com/CEnroth/k0s-cilium-longhorn-argocd.git" ]]
        [[ $commit == "$EXPECTED_COMMIT" ]]
        [[ ${GIT_FETCH_FAIL:-0} == 0 ]]
        ;;
    rev-parse)
        [[ $1 == --verify && $2 == 'FETCH_HEAD^{commit}' ]]
        printf '%s\n' "${GIT_FETCHED_COMMIT:-$EXPECTED_COMMIT}"
        ;;
    archive)
        [[ $1 == --format=tar && $2 == "$EXPECTED_COMMIT" ]]
        [[ ${GIT_FETCHED_COMMIT:-$EXPECTED_COMMIT} == "$EXPECTED_COMMIT" ]]
        tar -cf - -C "$FIXTURE_DIR" .
        ;;
    *)
        exit 2
        ;;
esac
EOF
chmod +x "$tmp/bin/git"
: > "$tmp/fixture/install.sh"
printf 'CLUSTER_MODE="single"\n' > "$tmp/fixture/config.env.example"
export PATH="$tmp/bin:$PATH"
export FIXTURE_DIR="$tmp/fixture"

commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
export EXPECTED_COMMIT="$commit"
if [[ $EUID -eq 0 ]]; then
    if (cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only >/dev/null 2>&1); then
        echo "Bootstrap allowed preparation as root." >&2
        exit 1
    fi
    echo "Bootstrap root refusal check passed."
    exit 0
fi

if bash "$ROOT_DIR/bootstrap.sh" main --prepare-only >/dev/null 2>&1; then
    echo "A branch name was accepted instead of a commit ID." >&2
    exit 1
fi
if bash "$ROOT_DIR/bootstrap.sh" "$commit" >/dev/null 2>&1; then
    echo "Bootstrap accepted a command that omitted --prepare-only." >&2
    exit 1
fi

(cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only)
prepared="$tmp/work space/k0s-platform-$commit"
[[ -f $prepared/install.sh && -f $prepared/config.env ]]
cmp -s "$prepared/config.env" "$prepared/config.env.example"
printf 'custom configuration\n' > "$prepared/config.env"
if (cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only >/dev/null 2>&1); then
    echo "An existing installation directory was overwritten." >&2
    exit 1
fi
[[ $(<"$prepared/config.env") == 'custom configuration' ]]

if (cd "$tmp/integrity" && GIT_FETCHED_COMMIT=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb \
    bash "$ROOT_DIR/bootstrap.sh" "$commit" --prepare-only >/dev/null 2>&1); then
    echo "A different commit returned by Git was accepted." >&2
    exit 1
fi
[[ ! -e "$tmp/integrity/k0s-platform-$commit" ]]

export EXPECTED_COMMIT=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
if (cd "$tmp/work space" && GIT_FETCH_FAIL=1 bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT" --prepare-only >/dev/null 2>&1); then
    echo "A failed Git fetch was accepted." >&2
    exit 1
fi
[[ ! -e "$tmp/work space/k0s-platform-$EXPECTED_COMMIT" ]]
[[ -z $(find "$tmp/work space" -maxdepth 1 -name '.k0s-bootstrap.*' -print) ]]

printf 'unexpected configuration\n' > "$tmp/fixture/config.env"
export EXPECTED_COMMIT=dddddddddddddddddddddddddddddddddddddddd
if (cd "$tmp/work space" && bash "$ROOT_DIR/bootstrap.sh" "$EXPECTED_COMMIT" --prepare-only >/dev/null 2>&1); then
    echo "A commit containing config.env was accepted." >&2
    exit 1
fi
[[ ! -e "$tmp/work space/k0s-platform-$EXPECTED_COMMIT" ]]
rm "$tmp/fixture/config.env"

echo "Bootstrap checks passed."

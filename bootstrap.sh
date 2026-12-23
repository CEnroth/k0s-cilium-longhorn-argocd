#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    printf 'Usage: bash bootstrap.sh <40-character-commit-id> --prepare-only\n' >&2
    exit 1
}

[[ $# -eq 2 && $2 == --prepare-only ]] || usage
commit=$1
[[ $commit =~ ^[0-9a-f]{40}$ ]] || usage

if [[ $EUID -eq 0 ]]; then
    printf 'Do not run bootstrap as root. Review the prepared files, then run install.sh with sudo.\n' >&2
    exit 1
fi

for dependency in git tar; do
    if ! command -v "$dependency" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "$dependency" >&2
        exit 1
    fi
done

destination="$(pwd -P)/k0s-platform-$commit"
if [[ -e $destination || -L $destination ]]; then
    printf 'Directory already exists: %s\nRun its install.sh to resume; it will not be overwritten.\n' "$destination" >&2
    exit 1
fi

umask 077
temporary=$(mktemp -d "$(pwd -P)/.k0s-bootstrap.XXXXXXXX")
trap 'rm -rf -- "$temporary"' EXIT
repository="$temporary/repository"
source_dir="$temporary/source"
template_dir="$temporary/empty-template"
mkdir "$repository" "$source_dir" "$template_dir"

export GIT_CONFIG_NOSYSTEM=1
export GIT_CONFIG_GLOBAL=/dev/null
export GIT_TERMINAL_PROMPT=0
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY
unset GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_NAMESPACE
unset GIT_CONFIG_COUNT GIT_CONFIG_PARAMETERS GIT_ASKPASS SSH_ASKPASS
git -C "$repository" init --quiet --template="$template_dir"
git -C "$repository" -c core.hooksPath=/dev/null \
    fetch --quiet --no-tags --depth=1 \
    "https://github.com/CEnroth/k0s-cilium-longhorn-argocd.git" "$commit"
fetched_commit=$(git -C "$repository" rev-parse --verify 'FETCH_HEAD^{commit}')
[[ $fetched_commit == "$commit" ]] || {
    printf 'Git returned commit %s, expected %s; refusing to continue.\n' "$fetched_commit" "$commit" >&2
    exit 1
}
git -C "$repository" -c core.hooksPath=/dev/null \
    archive --format=tar "$fetched_commit" | tar -xf - -C "$source_dir"
[[ -f $source_dir/install.sh && ! -L $source_dir/install.sh &&
   -f $source_dir/config.env.example && ! -L $source_dir/config.env.example ]] || {
    printf 'The selected commit is missing the installer or example configuration.\n' >&2
    exit 1
}
[[ ! -e $source_dir/config.env && ! -L $source_dir/config.env ]] || {
    printf 'The archive already contains config.env; refusing to overwrite it.\n' >&2
    exit 1
}
cp "$source_dir/config.env.example" "$source_dir/config.env"

mv -T --no-clobber "$source_dir" "$destination"
[[ ! -e $source_dir ]] || {
    printf 'Directory appeared during download: %s\n' "$destination" >&2
    exit 1
}
printf 'Prepared: %s\n' "$destination"
printf 'Review the files, then run: sudo bash "%s/install.sh"\n' "$destination"

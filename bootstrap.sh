#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    printf 'Usage: bash bootstrap.sh <40-character-commit-id> [--prepare-only]\n' >&2
    exit 1
}

[[ $# -ge 1 && $# -le 2 ]] || usage
commit=$1
[[ $commit =~ ^[0-9a-f]{40}$ ]] || usage
prepare_only=false
if [[ $# -eq 2 ]]; then
    [[ $2 == --prepare-only ]] || usage
    prepare_only=true
fi

if ! $prepare_only && [[ $EUID -ne 0 ]]; then
    printf 'Run with sudo, or use --prepare-only to download without installing.\n' >&2
    exit 1
fi

destination="$(pwd -P)/k0s-platform-$commit"
if [[ -e $destination || -L $destination ]]; then
    printf 'Directory already exists: %s\nRun its install.sh to resume; it will not be overwritten.\n' "$destination" >&2
    exit 1
fi

umask 077
temporary=$(mktemp -d "$(pwd -P)/.k0s-bootstrap.XXXXXXXX")
trap 'rm -rf -- "$temporary"' EXIT
archive="$temporary/source.tar.gz"
source_dir="$temporary/source"
mkdir "$source_dir"

curl --fail --silent --show-error --location --retry 3 \
    --proto '=https' --proto-redir '=https' --tlsv1.2 \
    --output "$archive" \
    "https://github.com/CEnroth/k0s-cilium-longhorn-argocd/archive/${commit}.tar.gz"
tar -xzf "$archive" --strip-components=1 -C "$source_dir"
[[ -f $source_dir/install.sh && ! -L $source_dir/install.sh &&
   -f $source_dir/config.env.example && ! -L $source_dir/config.env.example ]] || {
    printf 'The downloaded archive is missing the installer or example configuration.\n' >&2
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

if $prepare_only; then
    printf 'Review the files, then run: sudo bash "%s/install.sh"\n' "$destination"
else
    bash "$destination/install.sh"
fi

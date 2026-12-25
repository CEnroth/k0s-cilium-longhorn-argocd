#!/usr/bin/env bash

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$*"
}

die() {
    log "ERROR: $*" >&2
    exit 1
}

require_root() {
    [[ $EUID -eq 0 ]] || die "Run as root, for example: sudo bash $1"
}

load_config() {
    local file="$1"
    [[ -f "$file" ]] || die "Missing $file. Copy config.env.example to config.env first."
    # This file is executable shell configuration and must be trusted by root.
    # shellcheck disable=SC1090
    source "$file"
    for name in CLUSTER_MODE LONGHORN_REPLICAS K0S_VERSION HELM_VERSION CILIUM_VERSION \
        GATEWAY_API_VERSION METRICS_SERVER_VERSION LONGHORN_VERSION ARGOCD_VERSION POD_CIDR SERVICE_CIDR \
        LONGHORN_DATA_PATH TIMEOUT; do
        [[ -n "${!name:-}" ]] || die "Missing configuration value: $name"
    done
    [[ $CLUSTER_MODE == single || $CLUSTER_MODE == multi ]] || die "CLUSTER_MODE must be single or multi."
    [[ $LONGHORN_REPLICAS =~ ^[1-9][0-9]*$ ]] || die "LONGHORN_REPLICAS must be a positive integer."
    if [[ $CLUSTER_MODE == single && $LONGHORN_REPLICAS != 1 ]]; then
        die "Single-node installations require LONGHORN_REPLICAS=1."
    fi
    if [[ $CLUSTER_MODE == multi && $LONGHORN_REPLICAS -lt 2 ]]; then
        die "Multi-node installations require at least two Longhorn replicas."
    fi
    [[ $TIMEOUT =~ ^[1-9][0-9]*[smh]$ ]] || die "TIMEOUT must be a duration such as 15m."
    [[ $LONGHORN_DATA_PATH == /* ]] || die "LONGHORN_DATA_PATH must be absolute."
    [[ $METRICS_SERVER_VERSION =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] \
        || die "METRICS_SERVER_VERSION must be an exact version such as v0.9.2."
}

check_host() {
    [[ -r /etc/os-release ]] || die "Cannot identify the operating system."
    # shellcheck disable=SC1091
    source /etc/os-release
    [[ $ID == ubuntu && $VERSION_ID == 26.04 ]] || die "Ubuntu 26.04 is required."
    [[ $(ps -p 1 -o comm=) == systemd ]] || die "systemd must be running."
    case "$(uname -m)" in
        x86_64) ARCH=amd64 ;;
        aarch64) ARCH=arm64 ;;
        *) die "Only amd64 and arm64 are supported." ;;
    esac
    if [[ -n $(swapon --noheadings --show) ]]; then
        die "Swap is enabled. Disable it persistently before installation."
    fi
}

prepare_host() {
    log "Installing host prerequisites"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y ca-certificates curl iproute2 open-iscsi nfs-common python3
    systemctl enable --now iscsid
    configure_longhorn_mount_propagation
}

configure_longhorn_mount_propagation() {
    local propagation unit_file generated
    mkdir -p "$LONGHORN_DATA_PATH"
    propagation=$(findmnt -n -o PROPAGATION -T "$LONGHORN_DATA_PATH") \
        || die "Cannot determine mount propagation for $LONGHORN_DATA_PATH."
    if [[ $propagation == shared* ]] \
        && ! grep -qi microsoft /proc/sys/kernel/osrelease; then
        return
    fi
    if [[ $propagation != shared* ]]; then
        mount --make-rshared / \
            || die "Cannot make the root filesystem shared for Longhorn."
    fi
    unit_file=/etc/systemd/system/k0s-longhorn-mount-propagation.service
    generated=$(mktemp)
    cat > "$generated" <<'EOF'
[Unit]
Description=Shared root mount propagation for Longhorn
After=local-fs.target
Before=k0scontroller.service k0sworker.service

[Service]
Type=oneshot
ExecStart=/usr/bin/mount --make-rshared /
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
EOF
    if [[ -f $unit_file ]]; then
        cmp -s "$generated" "$unit_file" \
            || die "Existing $unit_file differs; refusing to replace it."
    else
        install -m 0644 "$generated" "$unit_file"
    fi
    rm -f "$generated"
    systemctl daemon-reload
    systemctl enable --now k0s-longhorn-mount-propagation.service
    propagation=$(findmnt -n -o PROPAGATION -T "$LONGHORN_DATA_PATH") \
        || die "Cannot verify mount propagation for $LONGHORN_DATA_PATH."
    [[ $propagation == shared* ]] \
        || die "$LONGHORN_DATA_PATH must be on a shared mount for Longhorn."
}

install_k0s_binary() {
    if command -v k0s >/dev/null 2>&1; then
        [[ $(k0s version) == "$K0S_VERSION" ]] || die "Existing k0s has a different version."
        return
    fi
    local tmp base asset
    tmp=$(mktemp -d)
    base="https://github.com/k0sproject/k0s/releases/download/${K0S_VERSION}"
    asset="k0s-${K0S_VERSION}-${ARCH}"
    curl -fsSL --retry 3 "$base/$asset" -o "$tmp/$asset"
    curl -fsSL --retry 3 "$base/sha256sums.txt" -o "$tmp/sha256sums.txt"
    (cd "$tmp" && awk -v asset="$asset" '$2 == "*" asset || $2 == asset' sha256sums.txt | sha256sum --check --status) \
        || die "k0s checksum verification failed."
    install -m 0755 "$tmp/$asset" /usr/local/bin/k0s
    rm -f "$tmp/$asset" "$tmp/sha256sums.txt"
    rmdir "$tmp"
}

install_helm_binary() {
    if command -v helm >/dev/null 2>&1; then
        [[ $(helm version --short) == "$HELM_VERSION"* ]] || die "Existing Helm has a different version."
        return
    fi
    local tmp asset expected
    tmp=$(mktemp -d)
    asset="helm-${HELM_VERSION}-linux-${ARCH}.tar.gz"
    curl -fsSL --retry 3 "https://get.helm.sh/$asset" -o "$tmp/$asset"
    expected=$(curl -fsSL --retry 3 "https://get.helm.sh/$asset.sha256sum")
    printf '%s  %s\n' "${expected%% *}" "$tmp/$asset" | sha256sum --check --status \
        || die "Helm checksum verification failed."
    tar -xzf "$tmp/$asset" -C "$tmp" "linux-${ARCH}/helm"
    install -m 0755 "$tmp/linux-${ARCH}/helm" /usr/local/bin/helm
    rm -f "$tmp/$asset" "$tmp/linux-${ARCH}/helm"
    rmdir "$tmp/linux-${ARCH}" "$tmp"
}

wait_for_api() {
    local end=$((SECONDS + 300))
    until k0s kubectl get --raw=/readyz >/dev/null 2>&1; do
        (( SECONDS < end )) || die "Timed out waiting for the Kubernetes API."
        sleep 5
    done
}

wait_for_resource() {
    timeout "$TIMEOUT" bash -c '
        until k0s kubectl get "$@" >/dev/null 2>&1; do sleep 5; done
    ' _ "$@" || die "Timed out waiting for resource: $*"
}

release_exists() {
    local namespace="$1" release="$2" version="$3" releases
    releases=$(helm list --namespace "$namespace" --all --filter "^${release}$" --output json) \
        || die "Cannot list Helm releases in $namespace."
    if [[ $releases == '[]' ]]; then
        return 1
    fi
    printf '%s' "$releases" | python3 -c '
import json, sys
items = json.load(sys.stdin)
name, version = sys.argv[1:]
if len(items) != 1 or items[0]["name"] != name or items[0]["chart"] != f"{name}-{version}" or items[0]["status"] != "deployed":
    sys.exit("Helm release exists with an unexpected version or status; inspect it before retrying.")
' "$release" "$version" || die "Cannot reuse Helm release $release."
    return 0
}

check_release_values() {
    local namespace="$1" release="$2" values
    shift 2
    values=$(helm get values "$release" --namespace "$namespace" --output json) \
        || die "Cannot read Helm values for $release."
    printf '%s' "$values" | python3 -c '
import json, sys
values = json.load(sys.stdin)
for expected in sys.argv[1:]:
    path, wanted = expected.split("=", 1)
    actual = values
    for key in path.split("."):
        if not isinstance(actual, dict) or key not in actual:
            sys.exit(f"Missing Helm value: {path}")
        actual = actual[key]
    if str(actual).lower() != wanted.lower():
        sys.exit(f"Helm value differs: {path}")
' "$@" || die "Helm configuration for $release differs from this installation."
}

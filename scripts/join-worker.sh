#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT_DIR/scripts/common.sh"
require_root "$0"
[[ $# == 1 && -r $1 ]] || die "Usage: sudo bash scripts/join-worker.sh /path/to/worker-token"
load_config "$ROOT_DIR/config.env"
check_host
mkdir -p /var/log/k0s-platform /var/lib/k0s-platform
chmod 700 /var/log/k0s-platform /var/lib/k0s-platform
exec > >(tee -a /var/log/k0s-platform/install.log) 2>&1
trap 'log "Worker installation failed on line $LINENO."' ERR
if [[ -f /var/lib/k0s-platform/worker-config.env ]]; then
    cmp -s "$ROOT_DIR/config.env" /var/lib/k0s-platform/worker-config.env \
        || die "config.env differs from the original worker installation."
else
    [[ ! -e /var/lib/k0s && ! -e /etc/k0s/k0s.yaml ]] \
        || die "Existing k0s data or configuration found. Use a fresh server."
    if systemctl cat k0scontroller.service >/dev/null 2>&1 || systemctl cat k0sworker.service >/dev/null 2>&1; then
        die "An existing k0s service was found. Use a fresh server."
    fi
    install -m 0600 "$ROOT_DIR/config.env" /var/lib/k0s-platform/worker-config.env
fi
prepare_host
install_k0s_binary
mkdir -p "$LONGHORN_DATA_PATH"
if systemctl cat k0sworker.service >/dev/null 2>&1; then
    systemctl is-active --quiet k0sworker || k0s start
    log "k0s worker already running"
else
    systemctl cat k0scontroller.service >/dev/null 2>&1 && die "This host is already a controller."
    k0s install worker --token-file "$1"
    k0s start
fi
log "Worker started. Verify its readiness on the controller."

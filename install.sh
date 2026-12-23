#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT_DIR/scripts/common.sh"
require_root "$0"
load_config "$ROOT_DIR/config.env"

case "${1:-}" in
    "") network_only=false ;;
    --network-only) network_only=true ;;
    *) die "Usage: sudo bash install.sh [--network-only]" ;;
esac
[[ $# -le 1 ]] || die "Usage: sudo bash install.sh [--network-only]"
check_host

mkdir -p /var/log/k0s-platform /var/lib/k0s-platform
chmod 700 /var/log/k0s-platform /var/lib/k0s-platform
exec > >(tee -a /var/log/k0s-platform/install.log) 2>&1
trap 'log "Installation failed on line $LINENO. See /var/log/k0s-platform/install.log."' ERR
log "Starting installation ($CLUSTER_MODE)"

if [[ -f /var/lib/k0s-platform/config.env ]]; then
    cmp -s "$ROOT_DIR/config.env" /var/lib/k0s-platform/config.env \
        || die "config.env differs from the original installation; refusing to change an existing cluster."
else
    [[ ! -e /var/lib/k0s && ! -e /etc/k0s/k0s.yaml ]] \
        || die "Existing k0s data or configuration found. Use a fresh server."
    if systemctl cat k0scontroller.service >/dev/null 2>&1 || systemctl cat k0sworker.service >/dev/null 2>&1; then
        die "An existing k0s service was found. Use a fresh server."
    fi
    if ss -H -ltn 'sport = :6443' | grep -q .; then
        die "TCP port 6443 is already in use. Use an isolated server."
    fi
    install -m 0600 "$ROOT_DIR/config.env" /var/lib/k0s-platform/config.env
fi

prepare_host
install_k0s_binary
install_helm_binary

if [[ -z ${API_ADDRESS:-} ]]; then
    API_ADDRESS=$(ip -4 route get 1.1.1.1 | awk '{for (i=1;i<=NF;i++) if ($i=="src") {print $(i+1); exit}}')
fi
[[ $API_ADDRESS =~ ^[0-9]+(\.[0-9]+){3}$ ]] || die "Set API_ADDRESS to the controller's IPv4 address."
ip -4 -o addr show | grep -Fq " $API_ADDRESS/" || die "API_ADDRESS is not assigned to this server."

export KUBECONFIG=/var/lib/k0s/pki/admin.conf
source "$ROOT_DIR/components/k0s/install.sh"
source "$ROOT_DIR/components/cilium/install.sh"
source "$ROOT_DIR/components/metrics-server/install.sh"
source "$ROOT_DIR/components/longhorn/install.sh"
source "$ROOT_DIR/components/argocd/install.sh"

install_controller
wait_for_api
install_cilium

if $network_only; then
    log "Networking is ready. Join workers, then run the installer without --network-only."
    exit 0
fi

install_metrics_server
install_longhorn
install_argocd
log "Installation complete. Argo CD: sudo bash \"$ROOT_DIR/components/argocd/port-forward.sh\""

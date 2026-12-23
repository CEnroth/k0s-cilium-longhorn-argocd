#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT_DIR/scripts/common.sh"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/single" "$tmp/multi" "$tmp/invalid" "$tmp/metrics-server"; rmdir "$tmp"' EXIT

cp "$ROOT_DIR/config.env.example" "$tmp/single"
load_config "$tmp/single"
[[ $CLUSTER_MODE == single && $LONGHORN_REPLICAS == 1 && $METRICS_SERVER_VERSION == v0.9.2 ]]

sed -e 's/CLUSTER_MODE="single"/CLUSTER_MODE="multi"/' \
    -e 's/LONGHORN_REPLICAS="1"/LONGHORN_REPLICAS="2"/' "$tmp/single" > "$tmp/multi"
load_config "$tmp/multi"
[[ $CLUSTER_MODE == multi && $LONGHORN_REPLICAS == 2 ]]

sed 's/LONGHORN_REPLICAS="1"/LONGHORN_REPLICAS="2"/' "$tmp/single" > "$tmp/invalid"
if (load_config "$tmp/invalid" >/dev/null 2>&1); then
    die "Invalid single-node replica count was accepted."
fi
sed 's/CLUSTER_MODE="single"/CLUSTER_MODE="multi"/' "$tmp/single" > "$tmp/invalid"
if (load_config "$tmp/invalid" >/dev/null 2>&1); then
    die "Invalid multi-node replica count was accepted."
fi
sed 's/METRICS_SERVER_VERSION="v0.9.2"/METRICS_SERVER_VERSION="latest"/' "$tmp/single" > "$tmp/invalid"
if (load_config "$tmp/invalid" >/dev/null 2>&1); then
    die "An unpinned Metrics Server version was accepted."
fi

source "$ROOT_DIR/components/metrics-server/install.sh"
METRICS_SERVER_LOG="$tmp/metrics-server"
k0s() {
    printf '%s\n' "$*" >> "$METRICS_SERVER_LOG"
}
timeout() {
    [[ $1 == "$TIMEOUT" && $2 == bash && $3 == -c ]]
}
install_metrics_server
grep -Fq "kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/$METRICS_SERVER_VERSION/components.yaml" "$METRICS_SERVER_LOG"
grep -Fq "kubectl -n kube-system rollout status deployment/metrics-server --timeout=$TIMEOUT" "$METRICS_SERVER_LOG"
grep -Fq "kubectl wait --for=condition=Available apiservice/v1beta1.metrics.k8s.io --timeout=$TIMEOUT" "$METRICS_SERVER_LOG"

helm() {
    printf '%s\n' "$HELM_OUTPUT"
}
HELM_OUTPUT='[]'
if release_exists kube-system cilium 1.20.6; then
    die "An absent release was reported as installed."
fi
HELM_OUTPUT='[{"name":"cilium","chart":"cilium-1.20.6","status":"deployed"}]'
release_exists kube-system cilium 1.20.6
if (release_exists kube-system cilium 1.20.5 >/dev/null 2>&1); then
    die "A release with a different version was accepted."
fi
HELM_OUTPUT='[{"name":"cilium","chart":"cilium-1.20.6","status":"failed"}]'
if (release_exists kube-system cilium 1.20.6 >/dev/null 2>&1); then
    die "A failed release was accepted."
fi
HELM_OUTPUT='{"kubeProxyReplacement":true,"gatewayAPI":{"enabled":true},"k8sServiceHost":"192.0.2.1","k8sServicePort":6443,"operator":{"replicas":1},"hubble":{"enabled":true,"relay":{"enabled":true},"ui":{"enabled":true,"service":{"type":"ClusterIP"}}}}'
check_release_values kube-system cilium kubeProxyReplacement=true gatewayAPI.enabled=true \
    k8sServiceHost=192.0.2.1 k8sServicePort=6443 operator.replicas=1 \
    hubble.enabled=true hubble.relay.enabled=true hubble.ui.enabled=true \
    hubble.ui.service.type=ClusterIP
if (check_release_values kube-system cilium gatewayAPI.enabled=false >/dev/null 2>&1); then
    die "A conflicting Helm value was accepted."
fi
if (check_release_values kube-system cilium missing.value=1 >/dev/null 2>&1); then
    die "A missing Helm value was accepted."
fi

log "Configuration and release checks passed."

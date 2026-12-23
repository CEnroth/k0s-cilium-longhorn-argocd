#!/usr/bin/env bash

install_metrics_server() {
    local manifest
    manifest="https://github.com/kubernetes-sigs/metrics-server/releases/download/${METRICS_SERVER_VERSION}/components.yaml"

    log "Installing Metrics Server ${METRICS_SERVER_VERSION}"
    k0s kubectl apply -f "$manifest"
    k0s kubectl -n kube-system rollout status deployment/metrics-server --timeout="$TIMEOUT"
    k0s kubectl wait --for=condition=Available apiservice/v1beta1.metrics.k8s.io --timeout="$TIMEOUT"

    log "Waiting for Metrics Server to return node metrics"
    timeout "$TIMEOUT" bash -c '
        until k0s kubectl top nodes >/dev/null 2>&1; do sleep 5; done
    ' || die "Metrics Server is not returning node metrics; check kubelet connectivity and TLS."
}

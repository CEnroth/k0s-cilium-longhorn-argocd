#!/usr/bin/env bash

install_cilium() {
    local crd
    log "Installing Gateway API CRDs"
    for crd in gatewayclasses gateways httproutes referencegrants grpcroutes backendtlspolicies tlsroutes; do
        k0s kubectl apply --server-side -f \
            "https://raw.githubusercontent.com/kubernetes-sigs/gateway-api/${GATEWAY_API_VERSION}/config/crd/standard/gateway.networking.k8s.io_${crd}.yaml"
        k0s kubectl wait --for=condition=Established --timeout="$TIMEOUT" \
            "crd/${crd}.gateway.networking.k8s.io"
    done
    if release_exists kube-system cilium "$CILIUM_VERSION"; then
        log "Cilium release already exists; verifying it"
        check_release_values kube-system cilium \
            kubeProxyReplacement=true gatewayAPI.enabled=true \
            "k8sServiceHost=$API_ADDRESS" k8sServicePort=6443 operator.replicas=1 \
            hubble.enabled=true hubble.relay.enabled=true hubble.ui.enabled=true \
            hubble.ui.service.type=ClusterIP
    else
        helm repo add cilium https://helm.cilium.io/
        helm repo update cilium
        helm install cilium cilium/cilium --namespace kube-system --version "$CILIUM_VERSION" \
            --set kubeProxyReplacement=true --set gatewayAPI.enabled=true \
            --set k8sServiceHost="$API_ADDRESS" --set k8sServicePort=6443 \
            --set operator.replicas=1 --set hubble.enabled=true \
            --set hubble.relay.enabled=true --set hubble.ui.enabled=true \
            --set hubble.ui.service.type=ClusterIP
    fi
    k0s kubectl -n kube-system rollout status daemonset/cilium --timeout="$TIMEOUT"
    k0s kubectl -n kube-system rollout status deployment/cilium-operator --timeout="$TIMEOUT"
    k0s kubectl -n kube-system rollout status deployment/hubble-relay --timeout="$TIMEOUT"
    k0s kubectl -n kube-system rollout status deployment/hubble-ui --timeout="$TIMEOUT"
    k0s kubectl wait --for=condition=Ready node --all --timeout="$TIMEOUT"
    wait_for_resource crd/ciliumgatewayclassconfigs.cilium.io
    k0s kubectl wait --for=condition=Established --timeout="$TIMEOUT" \
        crd/ciliumgatewayclassconfigs.cilium.io
    k0s kubectl apply -f "$ROOT_DIR/components/cilium/gateway-class.yaml"
    k0s kubectl wait --for=condition=Accepted gatewayclass/cilium-nodeport --timeout="$TIMEOUT"
}

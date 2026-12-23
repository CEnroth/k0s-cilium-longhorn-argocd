#!/usr/bin/env bash

install_longhorn() {
    local ready_nodes
    ready_nodes=$(k0s kubectl get nodes --no-headers | awk '$2 == "Ready" {count++} END {print count+0}')
    (( ready_nodes >= LONGHORN_REPLICAS )) \
        || die "Longhorn needs $LONGHORN_REPLICAS ready nodes; found $ready_nodes. Join workers first."
    [[ -d $LONGHORN_DATA_PATH ]] || mkdir -p "$LONGHORN_DATA_PATH"
    [[ -w $LONGHORN_DATA_PATH ]] || die "Longhorn data directory is not writable."
    k0s kubectl create namespace longhorn-system --dry-run=client -o yaml | k0s kubectl apply -f -
    if release_exists longhorn-system longhorn "$LONGHORN_VERSION"; then
        log "Longhorn release already exists; verifying it"
        check_release_values longhorn-system longhorn \
            "defaultSettings.defaultReplicaCount=$LONGHORN_REPLICAS" \
            "persistence.defaultClassReplicaCount=$LONGHORN_REPLICAS" \
            "defaultSettings.defaultDataPath=$LONGHORN_DATA_PATH" \
            csi.kubeletRootDir=/var/lib/k0s/kubelet
    else
        helm repo add longhorn https://charts.longhorn.io
        helm repo update longhorn
        helm install longhorn longhorn/longhorn --namespace longhorn-system --create-namespace \
            --version "$LONGHORN_VERSION" \
            --set "defaultSettings.defaultReplicaCount=$LONGHORN_REPLICAS" \
            --set "persistence.defaultClassReplicaCount=$LONGHORN_REPLICAS" \
            --set-string "defaultSettings.defaultDataPath=$LONGHORN_DATA_PATH" \
            --set-string csi.kubeletRootDir=/var/lib/k0s/kubelet
    fi
    k0s kubectl -n longhorn-system rollout status daemonset/longhorn-manager --timeout="$TIMEOUT"
    k0s kubectl -n longhorn-system rollout status deployment/longhorn-driver-deployer --timeout="$TIMEOUT"
    k0s kubectl -n longhorn-system rollout status deployment/longhorn-global-manager --timeout="$TIMEOUT"
    k0s kubectl -n longhorn-system rollout status deployment/longhorn-ui --timeout="$TIMEOUT"
    wait_for_resource -n longhorn-system daemonset/longhorn-csi-plugin
    k0s kubectl -n longhorn-system rollout status daemonset/longhorn-csi-plugin --timeout="$TIMEOUT"
    k0s kubectl get storageclass longhorn >/dev/null
}

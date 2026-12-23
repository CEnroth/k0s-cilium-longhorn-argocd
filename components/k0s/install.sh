#!/usr/bin/env bash

install_controller() {
    local generated
    generated=$(mktemp)
    cat > "$generated" <<EOF
apiVersion: k0s.k0sproject.io/v1beta1
kind: ClusterConfig
metadata:
  name: k0s
spec:
  api:
    address: $API_ADDRESS
  network:
    provider: custom
    podCIDR: $POD_CIDR
    serviceCIDR: $SERVICE_CIDR
    kubeProxy:
      disabled: true
  storage:
    type: etcd
EOF
    mkdir -p /etc/k0s
    if [[ -f /etc/k0s/k0s.yaml ]]; then
        cmp -s "$generated" /etc/k0s/k0s.yaml \
            || die "Existing /etc/k0s/k0s.yaml differs; refusing to replace it."
    else
        install -m 0600 "$generated" /etc/k0s/k0s.yaml
    fi
    rm -f "$generated"
    k0s config validate --config /etc/k0s/k0s.yaml
    if systemctl cat k0scontroller.service >/dev/null 2>&1; then
        systemctl is-active --quiet k0scontroller || k0s start
        log "k0s controller already running"
    else
        systemctl cat k0sworker.service >/dev/null 2>&1 && die "This host is already a k0s worker."
        k0s install controller -c /etc/k0s/k0s.yaml --enable-worker --no-taints
        k0s start
    fi
}

#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT_DIR/scripts/common.sh"
require_root "$0"
load_config "$ROOT_DIR/config.env"
export KUBECONFIG=/var/lib/k0s/pki/admin.conf
wait_for_api

address=${API_ADDRESS:-}
if [[ -z $address ]]; then
    address=$(ip -4 route get 1.1.1.1 | awk '{for (i=1;i<=NF;i++) if ($i=="src") {print $(i+1); exit}}')
fi
[[ $address =~ ^[0-9]+(\.[0-9]+){3}$ ]] || die "Cannot determine API_ADDRESS."

namespace="platform-test-$(date +%s)-$$"
k0s kubectl create namespace "$namespace"
cleanup() {
    local result=$?
    trap - EXIT
    log "Deleting temporary test namespace $namespace"
    if ! k0s kubectl delete namespace "$namespace" --wait=false; then
        log "Could not delete test namespace $namespace"
        result=1
    fi
    exit "$result"
}
trap cleanup EXIT

wait_for_resource -n "$namespace" serviceaccount/default

k0s kubectl -n "$namespace" apply -f - <<'EOF'
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: data
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: longhorn
  resources:
    requests:
      storage: 1Gi
---
apiVersion: v1
kind: Pod
metadata:
  name: web
  labels:
    app: web
spec:
  containers:
    - name: web
      image: busybox:1.36.1
      command: [sh, -c, "echo k0s-platform-ok > /data/index.html; exec httpd -f -p 8080 -h /data"]
      ports:
        - containerPort: 8080
      volumeMounts:
        - name: data
          mountPath: /data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: data
---
apiVersion: v1
kind: Service
metadata:
  name: web
spec:
  selector:
    app: web
  ports:
    - port: 8080
      targetPort: 8080
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: test
spec:
  gatewayClassName: cilium-nodeport
  listeners:
    - name: http
      protocol: HTTP
      port: 80
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: web
spec:
  parentRefs:
    - name: test
  rules:
    - backendRefs:
        - name: web
          port: 8080
EOF

k0s kubectl -n "$namespace" wait --for=jsonpath='{.status.phase}'=Bound pvc/data --timeout="$TIMEOUT"
k0s kubectl -n "$namespace" wait --for=condition=Ready pod/web --timeout="$TIMEOUT"
k0s kubectl -n "$namespace" wait --for=condition=Programmed gateway/test --timeout="$TIMEOUT"
wait_for_resource -n "$namespace" service/cilium-gateway-test
port=$(k0s kubectl -n "$namespace" get service cilium-gateway-test -o jsonpath='{.spec.ports[0].nodePort}')
[[ $port =~ ^[0-9]+$ ]] || die "Gateway service has no NodePort."
export address port
# Variables are expanded by the child shell.
# shellcheck disable=SC2016
timeout "$TIMEOUT" bash -c '
    until [[ $(curl -fsS --max-time 5 "http://$address:$port/" 2>/dev/null) == k0s-platform-ok ]]; do
        sleep 5
    done
' || die "Gateway NodePort test failed."
log "Longhorn volume and Cilium Gateway NodePort are working."

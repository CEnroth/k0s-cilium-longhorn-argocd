#!/usr/bin/env bash
set -Eeuo pipefail

exec k0s kubectl -n argocd port-forward --address 127.0.0.1 svc/argocd-server 8080:443

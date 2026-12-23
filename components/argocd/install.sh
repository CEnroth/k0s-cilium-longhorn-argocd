#!/usr/bin/env bash

install_argocd() {
    local marker=/var/lib/k0s-platform/argocd-version resources resource
    if [[ -f $marker ]]; then
        [[ $(<"$marker") == "$ARGOCD_VERSION" ]] || die "Installed Argo CD version differs from config.env."
    else
        [[ -z $(k0s kubectl get namespace argocd --ignore-not-found -o name) ]] \
            || die "An unmanaged argocd namespace exists; refusing to modify it."
        printf '%s\n' "$ARGOCD_VERSION" > "$marker"
    fi
    k0s kubectl create namespace argocd --dry-run=client -o yaml | k0s kubectl apply -f -
    k0s kubectl apply --server-side -n argocd -f \
        "https://raw.githubusercontent.com/argoproj/argo-cd/${ARGOCD_VERSION}/manifests/install.yaml"
    resources=$(k0s kubectl -n argocd get deployments,statefulsets -o name)
    [[ -n $resources ]] || die "No Argo CD workloads were found."
    while IFS= read -r resource; do
        k0s kubectl -n argocd rollout status "$resource" --timeout="$TIMEOUT"
    done <<< "$resources"
}

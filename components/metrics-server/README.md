# Metrics Server

Metrics Server is part of every base installation and is installed after Cilium,
once pod networking is ready. The pinned upstream release is `v0.9.2`, which
supports Kubernetes `1.34+` and therefore the configured k0s Kubernetes version.
The installer waits for the deployment, the Metrics APIService, and the first
node metrics.

Verify the API and get live resource usage:

```bash
sudo k0s kubectl get apiservice v1beta1.metrics.k8s.io
sudo k0s kubectl top nodes
sudo k0s kubectl top pods -A
```

The APIService should report `Available=True`. For troubleshooting:

```bash
sudo k0s kubectl -n kube-system get deployment,pods -l k8s-app=metrics-server
sudo k0s kubectl -n kube-system logs deployment/metrics-server
sudo k0s kubectl describe apiservice v1beta1.metrics.k8s.io
```

Metrics Server must reach the kubelet on each node (normally TCP `10250`) and
validate its serving certificate. The upstream manifest is used without
`--kubelet-insecure-tls`; fix certificate trust or network reachability rather
than disabling TLS verification by default.

Metrics Server provides current CPU and memory values to `kubectl top` and HPA.
It is not a historical monitoring store and does not replace Prometheus.

Upstream: [Metrics Server releases and requirements](https://github.com/kubernetes-sigs/metrics-server).

# Grafana Alloy

Installerar Alloy med Grafanas Helm-chart `1.17.0`. En enda Deployment använder
Kubernetes API för att samla in containerloggar från Pods och skicka dem till
Loki. Konfigurationen behöver inte läsa värdens loggfiler eller använda
`hostNetwork`.

Alloy behöver behörighet att upptäcka Pods och läsa deras loggar i klustret.
Insamling använder Kubernetes API och kan därför ge mer API-server- och
kubelet-trafik än lokal filläsning. Den här profilen passar en mindre
singlenode-installation; mät belastningen om klustret växer.

Alloy är konfigurerad att skicka till `loki-gateway` i namespace `loki`.
Därför måste `loki` väljas tillsammans med `alloy` i `APPS`. Synka Loki först,
kontrollera att den är Ready och synka därefter Alloy:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/loki.yaml
sudo k0s kubectl -n loki rollout status statefulset/loki
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/alloy.yaml
sudo k0s kubectl -n alloy get pods
```

Alloy samlar containerloggar, inte värdens systemd/journal-loggar. Grafanas
Alloy-webbgränssnitt exponeras inte externt.

Dokumentation: [Alloy på Kubernetes](https://grafana.com/docs/alloy/latest/set-up/install/kubernetes/)
och komponenterna [discovery.kubernetes](https://grafana.com/docs/alloy/latest/reference/components/discovery/discovery.kubernetes/)
och [loki.source.kubernetes](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.kubernetes/).

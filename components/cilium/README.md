# Cilium och Gateway API

Cilium installeras med kube-proxy replacement, Gateway API och Hubble aktiverade.
Gateway API:s CRD:er installeras före Cilium. Hubble Relay och UI ingår i samma
Cilium Helm-release; UI:t använder en intern ClusterIP-tjänst. `cilium-nodeport` är en GatewayClass som skapar
NodePort-tjänster; en Gateway och tillhörande HTTPRoute skapas av applikationen som
ska exponeras. Argo CD exponeras inte automatiskt.

Använd `gatewayClassName: cilium-nodeport` i din Gateway. Kubernetes tilldelar
NodePort-portar automatiskt. Visa dem med:

```bash
sudo k0s kubectl get gateway,httproute -A
sudo k0s kubectl get services -A
```

Tillåt vid behov de tilldelade portarna i brandväggen. En extern lastdelare kan senare
vidarebefordra trafik till noderna och deras NodePort-portar. Ingen
LoadBalancer-IP-pool behövs för detta.

GatewayClass-konfigurationen använder Ciliums `CiliumGatewayClassConfig`, som är ett
alpha-API. Se [Ciliums dokumentation](https://docs.cilium.io/en/stable/network/servicemesh/gateway-api/parameterized-gatewayclass/).

## Hubble

Hubble är alltid aktiverat som del av Cilium-installationen. Verifiera Relay och
UI efter installation:

```bash
sudo k0s kubectl -n kube-system rollout status deployment/hubble-relay
sudo k0s kubectl -n kube-system rollout status deployment/hubble-ui
sudo k0s kubectl -n kube-system port-forward svc/hubble-ui 12000:80
```

Öppna `http://localhost:12000` medan port-forward körs. UI:t är inte exponerat
via NodePort, Gateway eller publik ingress. Hubble visar nätverksflöden för
felsökning, men är inte en beständig logg- eller audit-historik. Hubble-metriker
för Prometheus är inte aktiverade av denna konfiguration.

I ett framtida multinode-kluster måste TCP 4244 tillåtas mellan noderna för
Hubble Relay. Se [Hubble-installationen](https://docs.cilium.io/en/stable/observability/hubble/setup/)
och [Hubble UI](https://docs.cilium.io/en/stable/observability/hubble/hubble-ui/).

# Cilium och Gateway API

Cilium installeras med kube-proxy replacement och Gateway API aktiverade. Gateway API:s
CRD:er installeras före Cilium. `cilium-nodeport` är en GatewayClass som skapar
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

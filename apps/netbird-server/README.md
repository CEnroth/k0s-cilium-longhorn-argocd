# NetBird-server

Officiell NetBird Helm-chart `2.0.1` (server `0.85.2`), en replika vardera av
Management, Signal, Relay och Dashboard. Management använder SQLite och en
Longhorn-PVC, som standard 1 GiB. Helm skapar konfiguration och tjänster.

Denna app installeras i serverklustret, inte i Routing Peer-klustret.
Den installerar inte Docker, Compose, Traefik eller NetBirds valfria reverse-proxyprodukt.

## Förutsättningar

- Grundplattformen inklusive Cilium Gateway API och Longhorn är Ready.
- GatewayClass `cilium-nodeport` finns, eller ange `GATEWAY_CLASS`.
- cert-manager och `CLUSTER_ISSUER` är klara, om inte `existing-secret` används.
- Verklig domän, DNS och ett betrott certifikat för slutlig klientverifiering.

`TRUSTED_PROXY_CIDRS` måste avse den direkta proxyns faktiska källadresser.
Kartlägg dessa i målklustret och använd minsta möjliga betrodda intervall.
Varken den offentliga lastdelarens adress eller Pod-CIDR är automatiskt rätt.

## Förbered och installera

Följ [huvudguiden](../README.md) för serverprofilen. Skapa först
krypterings- och autentiseringsnycklar på serverklustret:

```bash
sudo python3 apps/scripts/create-secret.py server \
  --kubeconfig /var/lib/k0s/pki/admin.conf
```

Skriptet vägrar ersätta befintliga nycklar. Behåll dessa med datan;
en ny datastore-nyckel kan inte läsa den gamla databasen.

För `CERT_MODE="existing-secret"` behöver du själv skapa en giltig TLS-Secret
`netbird-tls` i namespace `netbird-server`. Den förvaltas inte av denna app.

Publicera de genererade filerna, registrera profilen i Argo CD och välj Sync.
Första användaren skapas i NetBirds dashboard. Slutför detta innan tjänsten görs
allmänt åtkomlig, exempelvis från en betrodd intern anslutning med rätt DNS-namn.

## Trafik och NodePort

TLS termineras i Cilium. En HTTPRoute delar upp HTTP, WebSocket och gRPC på samma
värdnamn. gRPC använder HTTP/2 mot chartens separata `*-grpc`-Services med
`appProtocol: kubernetes.io/h2c`. Vanlig HTTP och WebSocket går till `*-http`.
Detta undviker blandning av överlappande HTTPRoute/GRPCRoute på samma hostname.
Inga sökvägar skrivs om. Långlivade backendregler har request-timeout avstängd.

HTTPS-tjänstens NodePort tilldelas av Kubernetes/Cilium, inte av skriptet:

```bash
sudo k0s kubectl -n netbird-server get services
```

Leta upp `cilium-gateway-netbird` och dess port för HTTPS. Konfigurera sedan:

| Publik port | Destination |
| --- | --- |
| TCP 443 | K0S-nodens HTTPS-NodePort för Gateway |
| UDP 3478 | K0S-nodens `STUN_NODE_PORT`, standard 30478 |

Använd en TCP-lastdelare/NAT som bevarar TLS till Cilium. Om lastdelaren i stället
terminerar HTTP måste HTTP/2, WebSocket och långlivade anslutningar utformas och
verifieras särskilt. DNS-namnet måste nå både HTTPS och STUN enligt dessa regler.

Den här konfigurationen använder Relay via HTTPS/WebSocket, inte QUIC.
Den kräver inte någon UDPRoute eller port 80 för DNS-01.
Skydda andra Kubernetes-/administrationsportar från Internet.

## Verifiering

```bash
sudo k0s kubectl -n netbird-server get pods,pvc
sudo k0s kubectl -n netbird-server get certificate
sudo k0s kubectl -n netbird-server get gateway netbird -o yaml
sudo k0s kubectl -n netbird-server get httproute netbird-http -o yaml
```

Kontrollera Ready för Certificate, Accepted/Programmed för Gateway och
Accepted/ResolvedRefs för routen. Kontrollera även PVC och Longhorn-volym.
Anslut därefter en extern klient:

```bash
netbird up --management-url https://vpn.example.com
netbird status -d
```

Exemplet ovan använder interaktiv inloggning; Setup Key kan användas för en
headless klient. Kräv fungerande Management, Signal och Relay/STUN, testa trafik
både direkt och via Relay och låt anslutningen vara aktiv/ledig längre än några
minuter för att upptäcka proxyers idle-timeouts.

WSL-rendering och localhost-port-forward verifierar inte detta externa flöde.

Källor: [NetBird Helm](https://docs.netbird.io/selfhosted/helm),
[chart](https://github.com/netbirdio/helms/tree/main/charts/netbird).

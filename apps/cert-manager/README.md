# cert-manager

Gemensam komponent för alla appar i ett kluster. Installeras bara en gång.
Använder officiell OCI-chart `v1.22.0`, CRD:er och Gateway API-stöd.
Versionsnumret kan ändras uttryckligen i `CERT_MANAGER_VERSION`.

## Välj certifikatläge

| `CERT_MODE` | Resultat |
| --- | --- |
| `cloudflare` | cert-manager och ACME ClusterIssuer med Cloudflare DNS-01 |
| `rfc2136` | cert-manager och ACME ClusterIssuer för dynamiska DNS-uppdateringar |
| `existing-issuer` | Ingen ny ClusterIssuer; använd befintlig `CLUSTER_ISSUER` |
| `existing-secret` | Ingen ny ClusterIssuer eller Certificate för NetBird |

Appurvalet styr själva installationen av cert-manager. Om den redan finns:
utelämna `cert-manager` från `APPS`. Låt inte två Argo CD-appar äga samma
installation eller ClusterIssuer.

DNS-01 kräver en riktig domän, DNS-behörigheter och möjlighet att verifiera TXT
publikt. Det räcker inte att domänen bara finns i intern DNS. Utgående HTTPS och
DNS måste fungera från klustret. Dessa två DNS-leverantörstyper stöds här; andra
leverantörer kan användas genom en befintlig ClusterIssuer.

Gemensamma inställningar:

```dotenv
CERT_MODE="cloudflare"
CLUSTER_ISSUER="netbird-acme"
ACME_EMAIL="admin@example.com"
DNS_ZONE="example.com"
ACME_SERVER="https://acme-staging-v02.api.letsencrypt.org/directory"
```

### Cloudflare

Skapa en API-token begränsad till aktuell zon, med Zone Read och DNS Edit.
Skapa Kubernetes-Secret på **serverklustret**, före första Sync:

```bash
sudo python3 apps/scripts/create-secret.py cloudflare \
  --kubeconfig /var/lib/k0s/pki/admin.conf
```

### RFC2136

Ange dessutom:

```dotenv
RFC2136_NAMESERVER="192.0.2.53:53"
RFC2136_TSIG_KEY_NAME="acme-key."
RFC2136_TSIG_ALGORITHM="HMACSHA256"
```

DNS-servern måste tillåta signerade TXT-uppdateringar för ACME-zonen.
Ange TSIG-hemlighetens base64-text när skriptet frågar:

```bash
sudo python3 apps/scripts/create-secret.py rfc2136 \
  --kubeconfig /var/lib/k0s/pki/admin.conf
```

## Installera och verifiera

Rendera/publicera profilen enligt [huvudguiden](../README.md), applicera endast
dess cert-manager-Application och välj Sync i Argo CD. ClusterIssuer har sync
wave 1 och skapas efter chartens första resurser. CRD:er kan därmed installeras
vid första synkroniseringen.

```bash
sudo k0s kubectl -n cert-manager get pods
sudo k0s kubectl wait --for=condition=Ready clusterissuer/netbird-acme --timeout=180s
```

Byt namnet om `CLUSTER_ISSUER` ändrats. Vid problem:

```bash
sudo k0s kubectl describe clusterissuer netbird-acme
sudo k0s kubectl -n cert-manager logs deployment/cert-manager --tail=100
```

Staging-certifikat är inte betrodda av webbläsare eller NetBird-klienter.
Efter lyckat DNS-01-test ändrar du `ACME_SERVER` till
`https://acme-v02.api.letsencrypt.org/directory`, renderar/publicerar igen och
synkroniserar. Kontrollera att ett nytt betrott certifikat faktiskt utfärdas innan
klienterna ansluts. Hoppa inte över TLS-verifiering i klienterna.

ClusterIssuer kan delas av andra appar. DNS-Secret ligger i `cert-manager`;
varje apps Certificate och resulterande TLS-Secret ligger i appens eget namespace.

Källor: [Helm](https://cert-manager.io/docs/installation/helm/),
[Cloudflare](https://cert-manager.io/docs/configuration/acme/dns01/cloudflare/),
[RFC2136](https://cert-manager.io/docs/configuration/acme/dns01/rfc2136/).

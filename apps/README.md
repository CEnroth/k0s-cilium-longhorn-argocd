# Valbara appar

Här finns separata, valbara Argo CD-applikationer:

| App | Användning |
| --- | --- |
| [cert-manager](cert-manager/README.md) | Gemensam certifikathantering, en installation per kluster |
| [sealed-secrets](sealed-secrets/README.md) | Krypterade Secret-manifest för ett specifikt kluster |
| [kyverno](kyverno/README.md) | Policy-controller; installeras före dess separata policyer |
| `kyverno-policies` | Två starter-regler i Audit-läge; kräver `kyverno` |
| [trivy-operator](trivy-operator/README.md) | Kontinuerlig skanning av images, konfiguration och RBAC |
| [kube-prometheus-stack](kube-prometheus-stack/README.md) | Prometheus, Alertmanager, Grafana och Kubernetes-metriker |
| [loki](loki/README.md) | Intern logglagring med sju dagars retention |
| [alloy](alloy/README.md) | Samlar Pod-loggar och skickar dem till Loki; kräver `loki` |
| [netbird-server](netbird-server/README.md) | Management med inbyggd identitetshantering, Signal, Relay och Dashboard |
| [netbird-routing-peer](netbird-routing-peer/README.md) | Routing till interna nät via din NetBird-server |

Grundinstallationen ändras inte och installerar inte dessa appar.
NetBird-server och Routing Peer förbereds för **olika kluster**.
MinIO är inte med i appkatalogen.
Renderings- och administrationsskripten kräver Python 3.10+ och standardbiblioteket.
App-testerna använder PyYAML; se testavsnittet längst ned.
Kubernetes-kommandona nedan körs i Ubuntu/WSL, från repots rot.
Se även [steg-för-steg-guiden för GitHub Desktop och release-taggar](../.github/README.md).

## 1. Förbered en klusterprofil

```bash
cp apps/config.env.example apps/server.env
# Redigera apps/server.env innan nästa kommando.
python3 apps/scripts/render.py --config apps/server.env
```

För serverklustret:

- Behåll `APPS="cert-manager,netbird-server"`.
- Ange `NETBIRD_DOMAIN`, `ACME_EMAIL`, `DNS_ZONE` och `CERT_MODE`.
- Ange `TRUSTED_PROXY_CIDRS` för de adresser Cilium Envoy faktiskt använder mot
  Management. Anta inte att det automatiskt är Pod-CIDR. Listan får inte vara tom
  eller innehålla `0.0.0.0/0`. Fastställ adresserna i målmiljön före driftsättning.
- Ange `GIT_REVISION` som en fullständig lowercase commit-SHA eller ett
  `vMAJOR.MINOR.PATCH`-release-tag. Grennamn som `main` avvisas.
- För detta repo är ett release-tag enklast eftersom renderade Argo CD-manifest
  ligger i samma repo och inte kan referera till sin egen commit-SHA. Välj tagget
  före rendering, checka in appkoden och de genererade filerna, skapa sedan ett
  signerat tag på den committen och skydda tagget mot ändring och borttagning i
  GitHub. Applicera inte Applications förrän tagget finns.
- Kontrollera även att `GIT_REPO_URL` pekar på repot där tagget eller committen
  finns. Argo CD hämtar koden från just den revisionen.

Välj bara de appar klustret ska ha. Exempel för ett kluster med säkerhetsverktyg:

```dotenv
APPS="sealed-secrets,kyverno,kyverno-policies,trivy-operator"
```

Versionerna är pinnade i `config.env.example`: Kyverno chart `3.10.0`,
Sealed Secrets chart `2.22.0`, Trivy Operator chart `0.39.0`.
Kyverno-policyer synkas separat först efter att Kyverno CRD/controller är Ready.
Sealed Secrets installeras före appar som använder `SealedSecret`-resurser.

Exempel för metrics och loggar:

```dotenv
APPS="kube-prometheus-stack,loki,alloy"
```

Kube-prometheus-stack kan användas ensam. Alloy kräver Loki i samma profil.
Väljer du både Loki och kube-prometheus-stack konfigureras Loki automatiskt som
en Grafana-datakälla. Versionsnummer för dessa charts är pinnade i
`config.env.example`.

För ett separat Routing Peer-kluster kopierar du samma exempelfil till
`apps/site-a.env` och ändrar exempelvis:

```dotenv
PROFILE="site-a"
APPS="netbird-routing-peer"
NETBIRD_MANAGEMENT_URL="https://vpn.example.com"
ROUTING_PEER_NAME="site-a-router"
POD_CIDR="10.244.0.0/16"
SERVICE_CIDR="10.96.0.0/12"
NETBIRD_OVERLAY_CIDR="100.64.0.0/10"
TARGET_CIDRS="10.20.0.0/16,192.168.10.0/24,203.0.113.0/24"
INTERNAL_DNS_SERVERS="192.168.10.53"
DNS_SUFFIXES="corp.example.com"
NETWORK_NAME="site-a-internal"
ACCESS_GROUP_IDS=""
ACCESS_PROTOCOL="tcp"
ACCESS_PORTS="443"
```

`203.0.113.0/24` är endast ett dokumentationsprefix. Byt till dina riktiga nät.
Kontrollera **verkliga** Pod-/Service-CIDR och Ciliums IPAM-pool i målklustret;
exempelvärdena ovan är inte automatisk detektering. De får inte överlappa målnäten
eller NetBirds overlay. Nuvarande stöd avser IPv4-prefix och IPv4-DNS-servrar.

```bash
python3 apps/scripts/render.py --config apps/site-a.env
```

Du kan också exportera variabler; de tar företräde över filens värden.
Filen läses som data: inga shellkommandon eller `$VARIABLE` expanderas.
Listor anges kommaseparerade. Okända nycklar avvisas.

## 2. Granska och publicera manifesten

Skriptet skapar endast valda appar:

```text
apps/clusters/<profil>/
├── applications/                # En Application per vald app
├── cert-manager/                # Endast om vald
├── kyverno/                     # Endast om vald
├── kyverno-policies/             # Endast om vald
├── sealed-secrets/              # Endast om vald
├── trivy-operator/               # Endast om vald
├── kube-prometheus-stack/        # Endast om vald
├── loki/                         # Endast om vald
├── alloy/                        # Endast om vald
├── netbird-server/              # Endast om vald
└── netbird-routing-peer/        # Endast om vald
```

Granska och checka in de genererade filerna under `apps/clusters/<profil>`,
tillsammans med appkoden. Lokala `apps/*.env` ignoreras av Git.
Genererade filer innehåller inga inloggningsuppgifter men kan innehålla interna
IP-adresser, DNS-namn och NetBird-grupp-ID:n. Använd ett privat repo om detta är
känsligt och konfigurera Argo CD:s repoåtkomst.

Ändra miljöfilen och kör skriptet igen vid konfigurationsändring; redigera inte
genererade filer för hand. Körningen är deterministisk för samma konfiguration.
Om appurval eller certifikatläge lämnar gamla filer stoppar skriptet med en lista.
Granska och ta bort just dessa filer uttryckligen, och rendera på nytt.
Inga appar avinstalleras av detta skript.

## 3. Installera endast dina valda appar

Skapa först nödvändiga Secrets enligt appens README. Kör sedan på **rätt kluster**:

```bash
sudo k0s kubectl apply -f apps/clusters/server/applications/cert-manager.yaml
```

Öppna Argo CD och välj **Sync**. Vänta tills cert-manager och eventuell
ClusterIssuer är klara innan NetBird-servern synkroniseras:

```bash
sudo k0s kubectl apply -f apps/clusters/server/applications/netbird-server.yaml
```

För de valbara säkerhetsapparna: installera Sealed Secrets och Kyverno först.
Vänta tills respektive controller är Ready innan du synkar applikationer som
använder `SealedSecret`, eller `kyverno-policies`:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/sealed-secrets.yaml
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kyverno.yaml
# Vänta på Ready, därefter:
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kyverno-policies.yaml
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/trivy-operator.yaml
```

Kyverno-startpolicyerna är Audit och inkluderar explicita undantag för
plattformens systemnamespace. Trivy node-infrastructure scanning är avstängd
tills k0s host paths har verifierats. Se app-README-filerna innan du skärper
policyer eller aktiverar denna skanning.

För metrics och loggar: skapa Grafana-admin Secret säkert enligt appens README,
synka kube-prometheus-stack, synka Loki och därefter Alloy:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kube-prometheus-stack.yaml
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/loki.yaml
# Vänta tills Loki är Ready, därefter:
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/alloy.yaml
```

På det separata Routing Peer-klustret:

```bash
sudo k0s kubectl apply -f apps/clusters/site-a/applications/netbird-routing-peer.yaml
```

Applicera **inte hela `apps`** rekursivt. Bara genererade Application-manifest är
ingångspunkter. Automatisk Sync, prune och kaskadradering är inte aktiverade.
Att ta bort en Application avinstallerar därför inte automatiskt dess resurser.
Avinstallation och radering av volymer görs medvetet och separat.

## Hemligheter

`scripts/create-secret.py` skapar Secrets direkt i ett uttryckligen angivet
kubeconfig-kluster. Det skriver inte ut eller sparar hemligheter lokalt och
vägrar ersätta en befintlig Secret. Det använder `kubectl` om det finns, annars
`k0s kubectl`. Kör med `sudo` när k0s admin-kubeconfig kräver det.

NetBirds API-token anges interaktivt först när nätverksplanen appliceras.
Lägg aldrig tokens, Setup Keys eller privata TLS-nycklar i miljöfiler eller Git.

## Tester utan installation

Enbart testerna använder PyYAML. Installera vid behov i en separat Python-miljö:

```bash
python3 -m venv /tmp/k0s-app-tests
/tmp/k0s-app-tests/bin/pip install -r apps/tests/requirements.txt
/tmp/k0s-app-tests/bin/python -m unittest discover -s apps/tests -v

# Kräver även Helm, kubectl (eller k0s) och åtkomst till publika chartregister:
APPS_HELM_TESTS=1 /tmp/k0s-app-tests/bin/python -m unittest discover -s apps/tests -v
```

Testerna kontrollerar konfiguration, appurval, nätöverlapp, OAuth-adresser,
API-anrop med en lokal testdubbel och Helm-renderade Services/NodePorts/PVC:er
för valda charts, inklusive monitoreringsapparna.
De ändrar inte klustret. Riktiga certifikat, klientanslutningar, routing och
DNS måste verifieras i målmiljön enligt respektive README.

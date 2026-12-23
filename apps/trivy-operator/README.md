# Trivy Operator

Installerar Trivy Operator som en valbar, klusteromfattande skanner:
Helm-chart `0.39.0`, Operator `0.37.0`. Den skannar workload-images,
konfiguration, RBAC och compliance och publicerar rapporter som Kubernetes-resurser.
Detta är Operatorn – inte Trivy CLI för byggpipelines.

## Installation och verifiering

Välj `trivy-operator` i `APPS`, rendera/publicera profilen och applicera:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/trivy-operator.yaml
sudo k0s kubectl -n trivy-operator get pods
sudo k0s kubectl get vulnerabilityreports -A
sudo k0s kubectl get configauditreports -A
sudo k0s kubectl get rbacassessmentreports -A
```

Operatorn kör en replika och högst två samtidiga scan-jobb för att hålla
belastningen rimlig på single-node. Den installerar inte en rapportdashboard och
blockerar inte Argo CD-synkroniseringar.

Node-infrastruktursskanning är avstängd i grundvärdena. Trivy Operators
node-collector använder värdpaths som varierar mellan Kubernetes-distributioner;
kontrollera k0s-sökvägar och jobbens säkerhetskontext innan den aktiveras.
Detta är särskilt viktigt i WSL. Workload- och konfigurationsskanning är fortfarande
på. Reports behålls sju dagar enligt värdena.

Skanning kräver att noder kan hämta scanner-image och sårbarhetsdata från
registry/internet. Begränsa egress eller konfigurera privata registry-credentials
om klustret saknar publik åtkomst. Skanningsrapporter kan avslöja sårbarheter,
image- och resursnamn; ge RBAC-åtkomst med eftertanke.

Använd Trivy CLI i CI för att skanna images före publicering. Operatorns rapporter
är efterhandsdetektion, inte en garanti eller admission-blockering.

Källor: [Trivy Operator](https://aquasecurity.github.io/trivy-operator/latest/)
och [installation](https://aquasecurity.github.io/trivy-operator/latest/getting-started/installation/).

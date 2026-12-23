# Kyverno

Valbar klusterpolicy-motor. Den här appen installerar endast Kyverno; börja
medvetet utan policyer som blockerar resurser. Chart `3.10.0` installerar
Kyverno `1.20.0` och sina CRD:er. Varje controller kör en replika, lämpligt för
ett single-node-test men inte hög tillgänglighet.

## Installation

Välj `kyverno` i `APPS` och rendera profilen enligt
[huvudguiden](../README.md). Publicera och applicera sedan endast:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kyverno.yaml
```

Synka i Argo CD och verifiera innan policyappen installeras:

```bash
sudo k0s kubectl -n kyverno get pods
sudo k0s kubectl wait --for=condition=Established \
  crd/clusterpolicies.kyverno.io --timeout=180s
```

Kyverno använder admission webhooks. Ett single-node-kluster har ingen reservnod
om dess controller eller nod ligger nere; synkronisera policyer först när
controller är frisk. Under framtida konfigurationsändringar kontrollera att
webhook-avbrott inte blockerar Argo CD, k0s eller återställningsåtgärder.

## Policyer och undantag

De två medföljande policyerna ligger i den separat valbara
`kyverno-policies`-appen och kör **Audit**, inte Enforce. De rapporterar explicit
`:latest`-taggar och containers utan CPU-/minnesrequests eller limits. De kräver
inte digest-pinning. Undantag görs för plattformsnamespace eftersom Cilium,
Longhorn och NetBird Routing Peer kan kräva privilegierade inställningar.

Efter att Kyverno är Ready, välj även `kyverno-policies` i `APPS`, rendera och
publicera igen. Applicera/synka policy-appen separat:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kyverno-policies.yaml
sudo k0s kubectl get clusterpolicies
sudo k0s kubectl get policyreports -A
sudo k0s kubectl get clusterpolicyreports
```

Granska rapporterna före varje eventuell Enforce-policy. Ändra inte dessa Audit-
policyer till Enforce globalt: börja i så fall med uttryckligt utvalda namespace
och testa Cilium, Longhorn, cert-manager, Argo CD samt båda NetBird-varianterna.
Undantagslistan är avsiktligt explicit; utöka den bara för verkliga systemnamespace.

Kubernetes inbyggda Pod Security Admission är ett enklare komplement för
standardworkloads. Kyverno ersätter inte klusterbackup eller image-skanning.

Källor: [Kyverno-installation](https://kyverno.io/docs/installation/installation/)
och [validering/Audit](https://kyverno.io/docs/policy-types/cluster-policy/validate/).

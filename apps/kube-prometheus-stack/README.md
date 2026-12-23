# kube-prometheus-stack

Installerar Prometheus Operator, Prometheus, Alertmanager, Grafana,
node-exporter och kube-state-metrics med chart `96.9.4`. Grafana och Prometheus
är inte exponerade externt. Använd port-forward för lokal åtkomst eller en
separat skyddad Gateway-konfiguration:

```bash
sudo k0s kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

## Hemligheter

Grafana använder en befintlig Secret i namespace `monitoring`:

- namn: `grafana-admin-credentials`
- nycklar: `admin-user` och `admin-password`

Skapa den via Sealed Secrets eller annan säker secret-hantering innan du synkar
appen. Lägg aldrig Grafana-lösenord i chart-värden eller Git.

## Lagring och retention

Värdena använder Longhorn: Grafana `5Gi`, Prometheus `20Gi`, Alertmanager
`2Gi`. Prometheus-data behålls i sju dagar, med en volymgräns på `16GB`.
PVC:erna är konfigurerade att behållas när resurser skalas ned eller tas bort.
Anpassa storlekar och retention till maskinens faktiska diskutrymme och
arbetsbelastning.

Välj `kube-prometheus-stack` i `APPS`, rendera profilen och synka:

```bash
sudo k0s kubectl create namespace monitoring
# Skapa grafana-admin-credentials i namespace monitoring säkert.
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/kube-prometheus-stack.yaml
sudo k0s kubectl -n monitoring get pods
```

Om även `loki` väljs lägger renderaren till Loki som Grafana-datakälla. Den
pekar på den interna Loki-gatewayen och kräver därför samma klusters `loki`-app.
Prometheus Stack kan också väljas separat för en installation utan logglagring.

Detta är en fullständig monitoreringsstack och kan använda betydande CPU, minne
och disk. Kontrollera resursåtgången på singlenode-servern efter synk.

Chart: [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts/tree/main/charts/kube-prometheus-stack).

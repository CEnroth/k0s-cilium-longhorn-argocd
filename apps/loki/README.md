# Loki

Installerar Loki med Grafanas officiella community-chart `7.7.0` i single-binary
-läge. Det är en enkel start för ett litet singlenode-kluster, inte en
högtilgänglig eller distribuerad loggplattform.

## Konfiguration

- Data lagras på en `20Gi` Longhorn-volym.
- Retention är satt till sju dagar och hanteras av Loki Compactor.
- Gateway är endast intern i klustret. `auth_enabled` är avstängt eftersom
  tjänsten inte exponeras externt; exponera inte gateway utan att först utforma
  autentisering och åtkomstkontroll.
- Cachekomponenter och Loki Canary är avstängda för att hålla resursåtgången nere.

Välj `loki` i `APPS` och rendera profilen enligt
[huvudguiden](../README.md). Synka sedan:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/loki.yaml
sudo k0s kubectl -n loki rollout status statefulset/loki
sudo k0s kubectl -n loki get pvc
```

Justera PVC-storlek och retention efter faktisk loggmängd och diskutrymme.
Longhorn-volymen skyddar inte mot förlust av själva noden eller klustret.
Loki är inte backup för applikationsdata.

Chartdokumentation: [Installera Loki med Helm](https://grafana.com/docs/loki/latest/setup/install/helm/)
och [Loki retention](https://grafana.com/docs/loki/latest/operations/storage/retention/).

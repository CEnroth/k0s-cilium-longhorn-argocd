# Longhorn

Single-node använder en replika. För multi-node sätts `CLUSTER_MODE="multi"` och
`LONGHORN_REPLICAS` till minst 2 innan installationen påbörjas. Anslut tillräckligt
många workers innan installationen fortsätter.

`LONGHORN_DATA_PATH` anger lagringskatalogen på varje nod och är som standard
`/var/lib/longhorn`. Förbered tillräckligt med ledigt diskutrymme på alla lagringsnoder.
Installationsskriptet installerar `open-iscsi` och `nfs-common` och startar `iscsid`.
CSI-drivrutinen konfigureras för k0s kubelet-katalog `/var/lib/k0s/kubelet`.

```bash
sudo k0s kubectl -n longhorn-system get pods
sudo k0s kubectl get storageclass
```

Se [Longhorns installationskrav](https://longhorn.io/docs/latest/deploy/install/).

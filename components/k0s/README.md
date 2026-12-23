# k0s

k0s installeras som controller med worker-funktion (`--enable-worker --no-taints`).
Kube-proxy är avstängd och Cilium ansvarar för nätverket. Ange `API_ADDRESS` i
`config.env` om automatisk detektering inte väljer en adress som är nåbar från alla
noder. Adressen används även av Cilium för direkt åtkomst till API-servern.

## Flera noder

1. På första servern, kopiera `config.env.example` till `config.env`, sätt
   `CLUSTER_MODE="multi"` och välj `LONGHORN_REPLICAS` till minst 2.
2. Kör `sudo bash install.sh --network-only`.
3. Skapa en kortlivad token på controllern:

   ```bash
   sudo sh -c 'umask 077; k0s token create --role=worker --expiry=1h > /root/worker.token'
   ```

4. Kopiera filerna till varje worker, eller hämta samma commit utan Git med
   `bootstrap.sh` och `--prepare-only` enligt rotens README. Kopiera samma `config.env`
   och token säkert till workern. Kör där:

   ```bash
   sudo bash scripts/join-worker.sh /root/worker.token
   ```

5. Kontrollera `sudo k0s kubectl get nodes` på controllern. Kör därefter
   `sudo bash install.sh` där. Ta bort tokenfilerna när de inte längre behövs.

Minst lika många noder som antalet repliker måste vara Ready. Samtliga workers
förbereds med iSCSI och NFS-klient av anslutningsskriptet.

## Ytterligare controllers

Ytterligare controllers ansluts enligt [k0s manual](https://docs.k0sproject.io/stable/k0s-multi-node/#5-add-controllers-to-the-cluster).
De behöver en controller-token och en konsekvent k0s-konfiguration, med adress
anpassad till respektive nod. Skriptet för workers ansluter inte controllers.
Hög tillgänglighet kräver ytterligare planering av datastore och API-adress.

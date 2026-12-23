# NetBird Routing Peer

En separat Argo CD-app på klustret som når dina interna mål via sin vanliga
gateway. Ansluter till din NetBird-server över HTTPS. Behöver inte cert-manager,
egen Gateway, publik IP eller exponerad Kubernetes-Service.

## Driftläge

- En vanlig pod, `hostNetwork: false`, en replika och `Recreate`.
- Versionslåst NetBird-klient `0.85.2`.
- Beständig identitet i `/var/lib/netbird` på en 1 GiB Longhorn-PVC.
- `/dev/net/tun` och capabilities `NET_ADMIN`, `SYS_ADMIN`, `SYS_RESOURCE`,
  i linje med NetBirds containeriserade routing-exempel. Ingen Kubernetes-API-token.
- eBPF WireGuard-proxyn är avstängd; Ciliums grundkonfiguration ändras inte.
- NetBird aktiverar normalt IP-forwarding i poddens nätverksnamnrymd.
- Readiness kontrollerar Management/Signal/Relay, liveness endast daemonen.
  Tillfälligt nätfel ska inte ge en omstartsloop.

Detta är en nätverksprivilegierad workload. Tillåt den bara på betrodda noder och
i ett dedikerat namespace. Pod Security Admission som förbjuder capabilities
eller hostPath måste hanteras uttryckligen av klusteradministratören.

Podden måste kunna nå samtliga mål och DNS-servrar, och noden måste ha TUN-stöd.
Podnätets Cilium-egress och målens brandväggar måste tillåta trafiken.
Vi aktiverar inte host networking och ändrar inte värdens sysctl automatiskt.
Om en miljö kräver host networking ska det utredas och testas separat, eftersom
det då delar routing och brandvägg med k0s/Cilium.

## 1. Förbered profilen

Se [huvudguiden](../README.md). Välj `APPS="netbird-routing-peer"` och en unik
`PROFILE`, `ROUTING_PEER_NAME` och `NETWORK_NAME` per plats.

Ange exakta `TARGET_CIDRS`, även publikt adresserade interna prefix.
Annonsera inte hela `10.0.0.0/8` eller `192.168.0.0/16` slentrianmässigt.
Rendereraren avvisar överlapp med angivna Pod-, Service- och NetBird-overlaynät.
Kontrollen gäller konfigurationen du anger; den undersöker inte det levande
klustret, nodens övriga nät eller fjärrklienternas lokala nät.

`INTERNAL_DNS_SERVERS` och `DNS_SUFFIXES` anges tillsammans, kommaseparerade.
DNS-servrar får egna `/32`-resurser så att klienterna kan nå dem via Routing Peer.
Det gör inte poddens egen DNS intern; det konfigurerar split DNS för tillåtna
NetBird-klienter.

## 2. Registrera klienten

På NetBird-servern: slutför onboarding och skapa en **icke-ephemeral Setup Key**
för Routing Peer. Använd en separat nyckel per plats och lämplig användningsgräns.
Skapa sedan Secret på **Routing Peer-klustret**:

```bash
sudo python3 apps/scripts/create-secret.py peer \
  --kubeconfig /var/lib/k0s/pki/admin.conf
```

Rendera/publicera profilen, registrera dess Application och välj Sync.
Kontrollera:

```bash
sudo k0s kubectl -n netbird-routing-peer get pods,pvc
sudo k0s kubectl -n netbird-routing-peer exec deployment/netbird-routing-peer \
  -- netbird status -d
```

Spara PVC:n mellan omstarter. Kopiera inte samma klientidentitet till två
samtidiga installationer. Ändra inte Management-URL för en befintlig identitet
utan planerad avregistrering/nyregistrering.

## 3. Konfigurera Networks och split DNS

Argo CD installerar klienten. **NetBirds Networks och policies är separata
API-objekt**, som vi applicerar uttryckligen efter onboarding:

1. Skapa en källgrupp i NetBird, exempelvis `site-a-users`.
2. Lägg endast de fjärrklienter som ska ha åtkomst i gruppen.
3. Ange gruppens ID i `ACCESS_GROUP_IDS`. Den inbyggda `All`-gruppen avvisas.
4. Välj `ACCESS_PROTOCOL` och `ACCESS_PORTS`. Standard är endast TCP 443.
   För TCP/UDP anges enskilda portar, inte intervall. `all` eller `icmp` kräver
   tom `ACCESS_PORTS`; `all` ger avsiktligt bredare åtkomst.
5. Rendera profilen på nytt och hämta Routing Peerns **ID** från NetBird.

Granska planen utan API-anrop:

```bash
python3 apps/scripts/configure-netbird.py \
  --plan apps/clusters/site-a/netbird-routing-peer/network-plan.json \
  --peer-id ROUTING_PEER_ID
```

Applicera med en Personal Access Token som anges interaktivt:

```bash
python3 apps/scripts/configure-netbird.py \
  --plan apps/clusters/site-a/netbird-routing-peer/network-plan.json \
  --peer-id ROUTING_PEER_ID --apply
```

Skriptet använder verifierad HTTPS och NetBirds `/api/networks`, resources,
routers, policies och DNS nameserver-grupper. Det skapar/uppdaterar:

- En namngiven Network, dess CIDR-resurser och en Routing Peer med masquerading.
- Policyer från uttryckligt valda källgrupper till respektive målresurs.
- Vid DNS: split-DNS för suffixen och TCP/UDP 53 till DNS-servrarnas exakta `/32`.

DNS-gruppen distribueras till samma källgrupper som åtkomstpolicyerna.
Masquerading gör att målnäten normalt inte behöver en returroute till overlayn;
med vanlig pod-egress kan även Cilium SNAT förekomma.

Körning kan upprepas utan dubbletter. Objekt identifieras med namn och ägarmärkning
i beskrivningen; manuellt skapade objekt med samma namn skrivs inte över.
Ändra inte ägarmärkningen. Det är ingen kontinuerlig Argo CD-reconciler för
NetBird-API:t: kör skriptet igen vid ändring.

Skriptet raderar inget automatiskt. Borttagna prefix eller gamla policyer ger ett
fel som kräver uttrycklig granskning/rensning i NetBird. Byter du `NETWORK_NAME`
eller `PROFILE` skapas en ny ägare; granska och avveckla tidigare objekt manuellt.
API-anrop är inte transaktionella: en avbruten körning kan ha skapat vissa objekt.
Rätta felet och kör igen.

## 4. Slutlig verifiering

Från en tillåten extern NetBird-klient:

- Kontrollera Management, Signal och Relay/STUN.
- Nå minst ett verkligt mål per CIDR på avsedd port.
- Slå upp ett internt fullständigt DNS-namn och testa suffixsökning.
- Verifiera att en otillåten klient och otillåtna portar inte får åtkomst.
- Starta om podden och kontrollera att samma peeridentitet och åtkomst återkommer.
- Kontrollera fortsatt funktion för k0s API, Cilium och vanliga poddar.

En grön pod är inte ett bevis för fungerande routing. Dessa tester kräver det
verkliga interna nätet och kan inte ersättas med en isolerad WSL-installation.

Källor: [Networks](https://docs.netbird.io/manage/networks),
[Routing Peers](https://docs.netbird.io/manage/networks/how-routing-peers-work),
[klientinställningar](https://docs.netbird.io/client/environment-variables).

# k0s-plattform

Installation av k0s, Cilium Gateway API med Hubble, Metrics Server, Longhorn och Argo CD på en ny Ubuntu Server 26.04.
Detta är en första implementation som ännu inte har verifierats på en riktig server.

Förutsättningar: rootåtkomst, curl, tar, internet, systemd, avstängd swap och en tom
server utan befintlig k0s-installation. Kör endast konfigurationsfiler som du litar på:
`config.env` läses som Bash av root.

## Installera från GitHub

När repot är offentligt och filerna publicerade kan du installera utan Git. Ersätt
commit-ID:t nedan med ett granskat, fullständigt commit-ID från GitHub:

```bash
COMMIT="<40 tecken långt commit-ID>"
curl -fsSLo bootstrap.sh "https://raw.githubusercontent.com/CEnroth/k0s-cilium-longhorn-argocd/$COMMIT/bootstrap.sh"
less bootstrap.sh
bash bootstrap.sh "$COMMIT" --prepare-only
cd "k0s-platform-$COMMIT"
# Granska installationsfilerna, config.env och de externa källorna.
sudo bash install.sh
```

Förberedelsesteget laddar ner samma commit och skapar `config.env` med single-node
som standard. Ingen GitHub-inloggning behövs när repot är offentligt. Som alternativ
till förberedelsesteget kan `sudo bash bootstrap.sh "$COMMIT"` installera direkt.
En befintlig katalog skrivs aldrig över; kör dess `install.sh` för att återuppta.
Hämtningen förlitar sig på GitHub och HTTPS; den verifierar inte någon separat
signatur eller kontrollsumma för arkivet.

## Installera från lokala filer

```bash
cp config.env.example config.env
sudo bash install.sh
```

Standard är en nod med en Longhorn-replika. Vill du använda flera noder, se
[k0s](components/k0s/README.md) och [Longhorn](components/longhorn/README.md).
Loggen finns på `/var/log/k0s-platform/install.log`. Kör samma kommando igen vid avbrott;
ändra inte konfigurationen för en redan påbörjad installation.

Metrics Server installeras alltid efter Cilium. När den är redo fungerar
`sudo k0s kubectl top nodes` och `sudo k0s kubectl top pods -A`. Se
[Metrics Server](components/metrics-server/README.md) om API:t inte blir tillgängligt.

Verifiera volym och Gateway/NodePort med `sudo bash scripts/verify.sh`. Testet skapar och
tar bort en tillfällig namespace, volym och NodePort-tjänst.

## Åtkomst till Argo CD

```bash
sudo bash components/argocd/port-forward.sh
```

Öppna `https://localhost:8080` på servern, eller använd en SSH-tunnel från din dator.
Mer information finns i [Argo CD](components/argocd/README.md).

## Dokumentation

- [k0s och anslutning av noder](components/k0s/README.md)
- [Cilium och Gateway API](components/cilium/README.md)
- [Metrics Server](components/metrics-server/README.md)
- [Longhorn](components/longhorn/README.md)
- [Argo CD](components/argocd/README.md)

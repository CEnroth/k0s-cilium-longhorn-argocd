# k0s-plattform

Installation av k0s, Cilium Gateway API, Longhorn och Argo CD på en ny Ubuntu Server 26.04.
Detta är en första implementation som ännu inte har verifierats på en riktig server.

## Installera

Förutsättningar: rootåtkomst, internet, systemd, avstängd swap och en tom server utan
befintlig k0s-installation. Kör endast konfigurationsfiler som du litar på: `config.env`
läses som Bash av root.

```bash
cp config.env.example config.env
sudo bash install.sh
```

Standard är en nod med en Longhorn-replika. Vill du använda flera noder, se
[k0s](components/k0s/README.md) och [Longhorn](components/longhorn/README.md).
Loggen finns på `/var/log/k0s-platform/install.log`. Kör samma kommando igen vid avbrott;
ändra inte konfigurationen för en redan påbörjad installation.

Verifiera volym och Gateway/NodePort med `sudo bash verify.sh`. Testet skapar och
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
- [Longhorn](components/longhorn/README.md)
- [Argo CD](components/argocd/README.md)

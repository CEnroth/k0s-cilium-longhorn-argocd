# Argo CD

Argo CD installeras med versionslåsta officiella manifest och en ClusterIP-tjänst.
Starta port-forward på servern:

```bash
sudo bash components/argocd/port-forward.sh
```

Öppna `https://localhost:8080`. Om du sitter på en annan dator kan du först skapa
en SSH-tunnel från den datorn:

```bash
ssh -L 8080:127.0.0.1:8080 användare@server
```

Hämta det initiala admin-lösenordet på servern utan att lägga det i loggen:

```bash
sudo k0s kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d
echo
```

Ändra lösenordet efter inloggning. Se [Argo CD Getting Started](https://argo-cd.readthedocs.io/en/stable/getting_started/).

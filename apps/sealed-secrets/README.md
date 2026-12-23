# Sealed Secrets

Installerar Sealed Secrets-controllern **en gång per kluster** med Bitnami-chart
`2.22.0` och controller `0.41.2`. Varje kluster har sina egna dekrypteringsnycklar;
en `SealedSecret` krypterad för ett kluster kan inte förutsättas fungera i ett annat.

## Installation och användning

Välj `sealed-secrets` i `APPS`, rendera/publicera profilen och applicera:

```bash
sudo k0s kubectl apply -f apps/clusters/<profil>/applications/sealed-secrets.yaml
sudo k0s kubectl -n sealed-secrets rollout status deployment/sealed-secrets
```

Hämta controllerns publika certifikat och använd `kubeseal` för att kryptera
Secret-manifest lokalt. Det publika certifikatet kan delas; det innehåller inte
dekrypteringsnyckeln:

```bash
kubeseal --controller-name sealed-secrets \
  --controller-namespace sealed-secrets --fetch-cert \
  > sealed-secrets-cert.pem

kubeseal --format yaml --cert sealed-secrets-cert.pem \
  < secret.yaml > sealed-secret.yaml
```

Granska att den indata som innehåller den ursprungliga Secret **inte checkas in**.
Checka endast den krypterade `SealedSecret`-resursen. Använd normalt strikt scope:
objektets namespace och namn måste matcha när hemligheten förseglas och återställs.
Skapa motsvarande namespace före appens `SealedSecret`.

## Säkerhetskopiering och återställning

Controllerns privata nyckel är kritisk klusterhemlighet. Om den förloras går det
inte att dekryptera befintliga SealedSecrets med nya controller-nycklar.
Säkerhetskopiera privata nycklar från namespace `sealed-secrets` krypterat,
utanför Git och utanför samma klusters felområde. Begränsa åtkomst och testa
återställning. **Säkerhetskopiera aldrig privata nycklar med exemplet ovan** –
det exemplet hämtar bara publik certifikatdata.

Avinstallera inte controllern eller radera nyckel-Secrets innan backup och
återställningsförfarande är verifierade. Sealed Secrets ersätter inte
credential-rotation, RBAC eller backup av själva applikationsdatan.

Vid flera kluster: hämta certifikat från rätt kluster och namnge certifikat och
arbetsflöde per kluster. Använd inte en gemensam `kubeseal`-certifikatfil av misstag.

Källor: [chart och användning](https://github.com/bitnami/sealed-secrets)
och [Helm repository](https://bitnami.github.io/sealed-secrets).

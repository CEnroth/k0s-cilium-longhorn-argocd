# GitHub Desktop: release-taggar för appar

Den här guiden beskriver hur du förbereder valbara appar för Argo CD och skapar
en skyddad versions-tagg med GitHub Desktop. Följ den när du publicerar en ny
uppsättning appmanifest.

## En gång: skydda release-taggar i GitHub

Detta görs på GitHubs webbplats, inte i GitHub Desktop:

1. Öppna repot på GitHub och gå till **Settings → Rules → Rulesets**.
2. Välj **New ruleset → New tag ruleset**.
3. Ange:
   - **Ruleset name:** `Protect release tags`
   - **Enforcement status:** `Active`
   - **Target tags:** inkludera `v*`
   - **Bypass list:** lämna tom
4. Under **Tag lifecycle**, markera **Restrict updates**, **Restrict deletions**
   och **Block force pushes**.
5. Låt **Restrict creations** vara omarkerad och klicka **Create**.

Det gör att en publicerad `v*`-tagg inte kan flyttas eller tas bort. Med
**Restrict creations** omarkerad kan alla som har skrivrättighet till repot skapa
en ny sådan tagg. Om bara du har skrivrättighet är det enklast att lämna den
omarkerad. Om flera personer kan skriva till repot, begränsa även vem som får
skapa taggar innan du använder flödet.

Kontrollera att rulesetet visas som **Active**. Rulesetet styr taggar, inte vem
som får ändra koden på standardgrenen.

## Varje gång du publicerar en ny appversion

Exemplet använder `v1.0.0`. Välj alltid en ny tagg; återanvänd eller flytta
aldrig en publicerad tagg.

### 1. Ange taggen i app-profilen

Öppna din lokala profilfil, till exempel `apps/server.env`, och ange:

```dotenv
GIT_REVISION="v1.0.0"
```

Profilfilen är lokal och ignoreras av Git. Taggen måste däremot finnas i de
genererade Argo CD-manifesten, så Argo CD hämtar appkoden från rätt version.

### 2. Skapa manifesten

Kör från repots rot i Ubuntu eller WSL:

```bash
python3 apps/scripts/render.py --config apps/server.env
```

Renderaren avvisar `main` och andra grenreferenser. Granska resultatet och
kontrollera att Argo CD-manifesten anger `targetRevision: v1.0.0`.

### 3. Checka in ändringarna med GitHub Desktop

1. Kontrollera att GitHub Desktop visar rätt repo och standardgren.
2. Under **Changes**, granska ändringarna i appkoden och
   `apps/clusters/<profil>/`.
3. Kontrollera att din lokala `apps/server.env` inte checkas in.
4. Skriv ett commit-meddelande, till exempel `Prepare apps release v1.0.0`,
   och välj **Commit to <branch>**.
5. Välj **Push origin**.

Taggen ska peka på en commit som redan innehåller både appkoden och de
genererade manifesten. Därför skapas taggen efter commiten.

### 4. Skapa och pusha taggen i GitHub Desktop

1. Öppna fliken **History**.
2. Högerklicka på commiten du nyss pushade.
3. Välj **Create Tag…**.
4. Skriv `v1.0.0` och välj **Create Tag**.

GitHub Desktop pushar normalt taggen automatiskt. I **History** ska taggen synas
vid rätt commit. En uppåtpil vid taggen betyder att den ännu inte har pushats.

### 5. Synka appen

När taggen finns på GitHub kan du applicera den genererade Argo CD
Application-filen och synka appen. Argo CD använder `v1.0.0` för att hämta
manifesten och appkoden från den committen.

Vid nästa ändring väljer du exempelvis `v1.0.1`, upprepar stegen och skapar en ny
commit och tagg. Om en publicerad tagg blev fel, skapa en ny versionshöjd tagg
i stället för att ändra eller ta bort den gamla.

## Vad taggskyddet inte gör

- **Bootstrap använder fortfarande en commit-SHA.** `bootstrap.sh` kräver en
  fullständig 40-teckens commit-SHA. `GIT_REVISION` är för Argo CD-apparna och
  kan vara en `vMAJOR.MINOR.PATCH`-tagg.
- **Hashen bekräftar innehållet, inte upphovspersonen.** Granska commiten och
  dess pull request i GitHub innan du använder den.
- **Taggskydd bekräftar inte en signatur.** GitHub Desktop skapar annoterade
  taggar; det är inte samma sak som en kryptografiskt signerad tagg. Signering
  kräver separat nyckelkonfiguration. Regeln **Require signed commits** gäller
  commit-signaturer och ersätter inte taggskyddet.
- **Taggskyddet skyddar inte standardgrenen.** För granskning av kodändringar
  behöver standardgrenen ett separat branch ruleset, till exempel med krav på
  pull request och godkända statuskontroller.

Mer information:

- [GitHub Desktop: hantera taggar](https://docs.github.com/en/desktop/managing-commits/managing-tags-in-github-desktop)
- [GitHub: skapa rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository)

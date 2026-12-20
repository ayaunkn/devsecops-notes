# Centralisation et métriques (Phase 6)

## 1. Tableau de bord automatique (GitHub Actions)
Le workflow **Metrics** tourne chaque lundi, ou à la demande via *Actions → Metrics → Run workflow*.
Il produit l'artefact `tableau-de-bord-devsecops` :
- `dashboard.html` : le tableau de bord à ouvrir dans un navigateur ;
- `metrics.json` : les données brutes, à réutiliser pour le rapport ;
- `metrics.md` : un résumé, aussi affiché dans le résumé du job.

| Métrique | Définition | Source |
|---|---|---|
| Durée du pipeline | médiane et P90 (min) par workflow, sur `main` | API Actions |
| Taux de succès | % de runs réussis sur `main` | API Actions |
| Livraisons bloquées | échecs de Security, Container ou Deploy (toutes branches) | API Actions |
| Vulnérabilités ouvertes | par sévérité et par outil | Code scanning (SARIF) |
| **MTTR** | moyenne de (date de correction − date de détection) des alertes corrigées | Code scanning |
| Délai Dependabot | temps moyen entre l'ouverture et la fusion d'une PR | API Pulls |
| Taux de faux positifs | exceptions documentées ÷ alertes totales | `.trivyignore`, `.gitleaksignore`, `.zap/rules.tsv`, `# nosec` |

## 2. DefectDojo (gestion centralisée des vulnérabilités)

### Installation locale (Docker Desktop)
```powershell
git clone https://github.com/DefectDojo/django-DefectDojo
cd django-DefectDojo
docker compose up -d
docker compose logs initializer | Select-String "Admin password"
```
Ouvrir http://localhost:8080 et se connecter avec l'utilisateur `admin`.
Récupérer ensuite la clé API : menu utilisateur → *API v2 Key*.

### Import des rapports du pipeline
```powershell
pip install -r requirements-dev.txt
$env:GITHUB_TOKEN = "<jeton fine-grained, lecture seule Actions>"
$env:DOJO_URL = "http://localhost:8080"
$env:DOJO_TOKEN = "<clé API DefectDojo>"
python scripts/defectdojo_import.py
```
Résultat : le produit **devsecops-notes**, avec l'engagement **CI/CD** et un test par outil
(Gitleaks, Semgrep, Bandit, Trivy, pip-audit, Checkov, Trivy image, ZAP).
On ré-importe après chaque run : DefectDojo déduplique et **ferme les vulnérabilités corrigées**.
Cela permet de suivre le MTTR et de trier (*Risk Accept*, *False Positive*) depuis une seule interface.

> Les jetons ne sont définis que dans la session PowerShell. Ils ne sont jamais écrits dans un fichier du dépôt.

## 3. Processus de triage
1. **Détection** : un outil remonte une alerte (PR, onglet Security ou DefectDojo).
2. **Qualification** (24 h) : vrai ou faux positif ? exploitable ? On regarde le CVSS, l'EPSS et la présence dans le catalogue CISA KEV.
3. **Décision**
   - **Corriger** dans le délai du SLA (`SECURITY-POLICY.md`).
   - **Faux positif** : exception versionnée (fichier d'ignore ou `# nosec`), avec justification et revue en PR.
   - **Risque accepté** : exception avec responsable et **date d'expiration**.
4. **Vérification** : le pipeline repasse au vert et DefectDojo ferme la vulnérabilité au ré-import.

### Exemple réel : triage des PR Dependabot (20/12/2026)

| PR | Mise à jour | Type | Checks | Décision |
|---|---|---|---|---|
| #10 | pytest-cov 7.0.0 → 7.1.0 | mineure (dev) | ❌ échec obsolète (branche antérieure au correctif `--preload`) | `@dependabot rebase`, puis fusionner |
| #7 | psycopg 3.2.12 → 3.3.10 | mineure | ✅ | fusionner |
| #6 | pytest 8.4.2 → 9.2.0 | **majeure** (dev) | ❌ même échec obsolète | rebase, lire le changelog, fusionner si vert |
| #9 | SQLAlchemy 2.0.44 → 2.1.10 | mineure mais API dépréciées | ✅ | lire les notes de migration, fusionner |
| #8 | gunicorn 23 → 27 | **majeure** | ✅ | vérifier `--preload` dans les notes, puis fusionner |
| #1, #3, #4, #5 | upload/download-artifact, setup-python, checkout | **majeures** (actions) | ✅ | fusionner une par une ; Dependabot conserve l'épinglage par SHA |

Les PR créées avant la Phase 5 ne lancent pas les nouveaux contrôles (zizmor, Scorecard) :
il faut les **rebaser** avant de les fusionner.

# Notes App : démo DevSecOps (PFA)

Petite application **web + API + PostgreSQL** (Flask) servant de support à la chaîne CI/CD sécurisée.

## Lancer en local

```bash
cp .env.example .env          # puis change le mot de passe
docker compose up --build
# http://localhost:8000 : créer un compte, puis écrire une note
```

Sans Docker :

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check . && pytest --cov=app
flask --app app.main run
```

## API

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | état de l'app |
| POST | `/api/register` | créer un compte `{username, password}` |
| POST | `/api/token` | se connecter `{username, password}`, renvoie un jeton valable 8 h |
| DELETE | `/api/token` | révoquer le jeton utilisé |
| GET | `/api/notes?q=mot` | lister ses notes, avec recherche facultative |
| POST | `/api/notes` | créer `{title, content}` |
| GET | `/api/notes/<id>` | lire une note |
| PUT | `/api/notes/<id>` | remplacer `{title, content}` |
| DELETE | `/api/notes/<id>` | supprimer |
| GET | `/api/diag/dns?host=nom` | résolution DNS (support de la démo) |

Les routes `/api/notes` exigent l'en-tête `Authorization: Bearer <jeton>` :

```bash
API=http://localhost:8000/api; JSON='Content-Type: application/json'
BODY='{"username":"demo","password":"choisis une phrase longue"}'
curl -X POST $API/register -H "$JSON" -d "$BODY"
TOKEN=$(curl -s -X POST $API/token -H "$JSON" -d "$BODY" | jq -r .token)
curl -X POST $API/notes -H "$JSON" -H "Authorization: Bearer $TOKEN" -d '{"title":"Hello"}'
```

## Sécurité de l'application

| Risque | Protection | Code |
|---|---|---|
| Accès aux notes d'un autre (IDOR, OWASP A01) | chaque requête est filtrée par propriétaire ; la note d'un autre renvoie 404 | `app/notes.py` |
| Vol de mots de passe | empreintes scrypt salées, 12 caractères minimum | `app/auth.py` |
| Force brute (A07) | 5 échecs en 15 min par compte et adresse IP, puis 429 | `app/auth.py` |
| Vol de session | cookie `HttpOnly`, `Secure`, `SameSite=Lax` ; jeton stocké haché et révoqué à la déconnexion | `app/auth.py` |
| CSRF | jeton Flask-WTF sur tous les formulaires ; l'API ignore les cookies | `app/main.py` |
| XSS et injection SQL (A03) | échappement Jinja, CSP sans script externe, requêtes paramétrées | `app/templates/`, `app/notes.py` |
| Absence de traces (A09) | journal JSON : connexions, échecs, blocages, modifications de notes | `app/audit.py` |

Limites connues : pas de réinitialisation de mot de passe ni de double authentification. Le formulaire
d'inscription révèle qu'un nom est déjà pris. Derrière un proxy, l'adresse IP vue est celle du proxy.

Une base créée avant l'ajout des comptes est mise à niveau au démarrage. Ses notes sont conservées,
mais n'ont pas de propriétaire et ne s'affichent donc plus.

Le cookie `Secure` fonctionne en HTTP sur `localhost` avec Chrome, Edge et Firefox. Pour un autre
navigateur ou une autre adresse sans HTTPS, définir `COOKIE_SECURE=false`, en local uniquement.

## Pipeline (Phase 1)

`.github/workflows/ci.yml` : lint (ruff) → tests, couverture ≥ 85 % (pytest) → build et démarrage
avec PostgreSQL → tests fonctionnels → scan **OWASP ZAP** connecté, avant la fusion.

Bonnes pratiques déjà appliquées : Dockerfile multi-stage, utilisateur non root (uid 10001),
image `slim`, HEALTHCHECK, `.dockerignore`, conteneur `read_only` + `no-new-privileges`,
en-têtes de sécurité HTTP, secrets hors du dépôt (`.env` ignoré), `permissions: contents: read`.

## Sécurité du code (Phase 2)

`.github/workflows/security.yml` : secrets (Gitleaks) · SAST (Semgrep, Bandit) · SCA (Trivy, pip-audit).
Seuils, SLA et gestion des faux positifs : voir [SECURITY-POLICY.md](SECURITY-POLICY.md).

Pour les développeurs, activer les contrôles avant commit :

```bash
pip install -r requirements-dev.txt
pre-commit install          # puis chaque git commit lance gitleaks + ruff
pre-commit run --all-files  # lancer manuellement sur tout le dépôt
```

## Conteneurs et supply chain (Phase 3)

`.github/workflows/container.yml` : Hadolint → Checkov → build → Trivy image → SBOM (Syft)
→ push `ghcr.io` → signature **Cosign keyless** + attestation SBOM → vérification.

Vérifier soi-même une image publiée :

```bash
cosign verify ghcr.io/<pseudo>/<depot>@sha256:<digest> \
  --certificate-identity "https://github.com/<pseudo>/<depot>/.github/workflows/container.yml@refs/heads/main" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## Déploiement staging + DAST (Phase 4)

`.github/workflows/deploy-staging.yml` se lance quand **Container** réussit sur `main` :
cluster Kubernetes éphémère (kind) → Kyverno + namespace *restricted* → 2 tests négatifs
(image non autorisée, pod privilégié : doivent être refusés) → `helm upgrade` de l'image **par digest**
→ tests fonctionnels → **OWASP ZAP** baseline (rapport HTML en artefact).

- Chart Helm : `deploy/helm/notes` (non-root, FS en lecture seule, `drop: ALL`, seccomp, NetworkPolicy,
  mot de passe généré et monté en fichier).
- Politiques : `deploy/policies/` · règles ZAP : `.zap/rules.tsv`.

## Sécurité de la chaîne (Phase 5)

Voir [docs/SECURITE-CHAINE-CICD.md](docs/SECURITE-CHAINE-CICD.md) : contrôles OWASP Top 10 CI/CD,
mesure avant/après, et configuration GitHub (ruleset, commits signés).

## Centralisation, métriques et démo (Phase 6)

- Workflow **Metrics** → tableau de bord HTML (durées, succès, livraisons bloquées, MTTR) :
  [docs/METRIQUES-ET-DEFECTDOJO.md](docs/METRIQUES-ET-DEFECTDOJO.md)
- Import DefectDojo : `scripts/defectdojo_import.py`
- Démonstration de soutenance : [docs/DEMO.md](docs/DEMO.md)

## Roadmap
- [x] Phase 1 : app + CI de base
- [x] Phase 2 : Gitleaks, Semgrep/Bandit, Trivy/pip-audit (SCA), Dependabot
- [x] Phase 3 : Hadolint, Checkov, Trivy image, Syft (SBOM), Cosign
- [x] Phase 4 : staging Kubernetes (kind) via Helm, Kyverno, Pod Security, OWASP ZAP
- [x] Phase 5 : épinglage SHA/digest, zizmor, Scorecard, CODEOWNERS, ruleset, commits signés
- [x] Phase 6 : métriques automatiques, DefectDojo, triage, scénario de démo

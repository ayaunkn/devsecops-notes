# Notes App : démo DevSecOps (PFA)

Petite application **web + API + PostgreSQL** (Flask) servant de support à la chaîne CI/CD sécurisée.

## Lancer en local

```bash
cp .env.example .env          # puis change le mot de passe
docker compose up --build
# http://localhost:8000  et  http://localhost:8000/api/notes
curl -X POST localhost:8000/api/notes -H 'Content-Type: application/json' -d '{"title":"Hello"}'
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
| GET | `/api/notes` | liste des notes |
| POST | `/api/notes` | créer `{title, content}` |
| GET | `/api/notes/<id>` | lire une note |
| DELETE | `/api/notes/<id>` | supprimer |

## Pipeline (Phase 1)

`.github/workflows/ci.yml` : lint (ruff) → tests + couverture (pytest) → build de l'image → smoke test.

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

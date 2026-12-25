# Politique de sécurité du pipeline

## 1. Principe
On démarre en **mode audit** (on mesure tout, on ne bloque que le plus grave),
puis on durcit les seuils phase après phase.

## 2. Contrôles et seuils (Phase 2)

| Contrôle | Outil | Où | Rapport complet | Bloque le pipeline si… |
|---|---|---|---|---|
| Secrets | Gitleaks | pre-commit + CI (tout l'historique) | SARIF | **n'importe quel secret** détecté |
| SAST | Semgrep (p/python, p/flask, p/owasp-top-ten) | CI | SARIF | règle de sévérité **ERROR** |
| SAST | Bandit | CI | SARIF | sévérité **HIGH** (confiance ≥ medium) |
| SCA | Trivy fs | CI | SARIF (+ licences) | CVE **CRITICAL ou HIGH avec correctif disponible** |
| SCA | pip-audit | CI | JSON | jamais (audit, recoupement avec Trivy) |
| Tests | pytest-cov | CI | XML | couverture **< 85 %** |

Ces contrôles tournent à chaque PR, à chaque push sur `main` et **chaque lundi**, car une CVE peut
être publiée sans que le code change.

### Phase 3 : conteneurs et chaîne d'approvisionnement

| Contrôle | Outil | Bloque si… |
|---|---|---|
| Lint Dockerfile | Hadolint | règle de niveau **warning** ou plus |
| IaC + workflows | Checkov | **tout** check en échec (sauf exception `skip-check` justifiée) |
| Scan d'image | Trivy image | CVE **CRITICAL/HIGH avec correctif** dans l'image finale |
| SBOM | Syft (CycloneDX + SPDX) | jamais (inventaire, joint à l'image) |
| Signature | Cosign keyless (OIDC GitHub → Sigstore) | signature ou attestation SBOM **non vérifiable** |

Règle de déploiement : **seule une image référencée par digest, signée par le workflow
`container.yml` de la branche `main`, avec une attestation SBOM valide, est déployable.**

### Phase 4 : déploiement et DAST

| Contrôle | Outil | Bloque si… |
|---|---|---|
| Admission : signature | Kyverno `verifyImages` | image non signée par `container.yml@main` ou sans attestation SBOM |
| Admission : registres | Kyverno | image hors `ghcr.io/ayaunkn/*` ou `postgres@sha256` |
| Pod Security Standards | label `restricted` sur le namespace | conteneur root, privilégié, capacités, pas de seccomp |
| Manifestes K8s / Helm | Checkov | tout check en échec |
| Déploiement | Helm `--rollback-on-failure` | pods non prêts → retour automatique à la version précédente |
| DAST (Pull Request puis staging) | OWASP ZAP baseline, connecté avec un compte jetable | règle classée **FAIL** dans `.zap/rules.tsv` (en-têtes de sécurité, XSS, SQLi, cookies…) |

## 3. Délais de correction (SLA)
| Sévérité (CVSS) | Délai |
|---|---|
| Critique (9.0-10) | 48 h, bloquant |
| Haute (7.0-8.9) | 7 jours, bloquant |
| Moyenne (4.0-6.9) | 30 jours |
| Basse (< 4.0) | au prochain cycle |

Pour prioriser deux vulnérabilités de même sévérité, on regarde l'**EPSS** (probabilité d'exploitation)
et la présence dans le catalogue **CISA KEV**.

## 4. Gestion des faux positifs et exceptions
Toute exception est **versionnée** et passe par une **revue de code** (Pull Request).

| Outil | Mécanisme |
|---|---|
| Gitleaks | empreinte dans `.gitleaksignore` |
| Semgrep | commentaire `# nosemgrep: <id-règle>` sur la ligne |
| Bandit | commentaire `# nosec B<numéro>` sur la ligne |
| Trivy | identifiant CVE dans `.trivyignore` |

Chaque exception indique : **justification, responsable, date d'expiration**.
Un secret réellement fuité n'est **jamais** une exception : il est révoqué puis remplacé.

## 5. Évolution prévue
- Après stabilisation : Semgrep WARNING et Trivy MEDIUM passent en bloquant.

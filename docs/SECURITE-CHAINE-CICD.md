# Sécurisation de la chaîne CI/CD (Phase 5)

Référentiel : **OWASP Top 10 CI/CD Security Risks**. Pour chaque risque : le contrôle appliqué
et où trouver la **preuve** (à capturer pour le rapport).

| Risque OWASP | Contrôle appliqué | Preuve |
|---|---|---|
| **CICD-SEC-1** Contrôle de flux insuffisant | Ruleset sur `main` : PR obligatoire, checks de sécurité requis, pas de force-push ni suppression, historique linéaire | Settings → Rules → *Protection de main* (`deploy/github/ruleset-main.json`) |
| **CICD-SEC-2** Gestion des identités | Commits **signés** obligatoires, `CODEOWNERS`, aucun accès « bypass » | Badge *Verified* sur les commits, `.github/CODEOWNERS` |
| **CICD-SEC-3** Abus de la chaîne de dépendances | Versions épinglées (`requirements.txt`), SCA Trivy + pip-audit, Dependabot | Workflow *Security*, PR Dependabot |
| **CICD-SEC-4** Exécution de pipeline empoisonné (PPE) | `pull_request` (jamais `pull_request_target`), `workflow_run` limité aux push de ce dépôt, aucune expression `${{ }}` contrôlable dans `run:` | zizmor : *No findings* |
| **CICD-SEC-5** Contrôle d'accès du pipeline (PBAC) | `permissions: contents: read` par défaut, droits élevés **par job** uniquement (`packages`, `id-token`, `security-events`) | En-tête de chaque workflow |
| **CICD-SEC-6** Hygiène des identifiants | **Aucun secret statique** : `GITHUB_TOKEN` éphémère, signature Cosign *keyless* via **OIDC**, `persist-credentials: false`, Gitleaks (pre-commit + CI), mot de passe BD généré dans le cluster et monté en fichier | Settings → Secrets : vide ; journal Rekor |
| **CICD-SEC-7** Configuration non sécurisée | Runners GitHub **éphémères** (VM neuve par job, détruite après), Checkov sur les workflows, zizmor | Workflow *Container* (Checkov), *Security* (zizmor) |
| **CICD-SEC-8** Services tiers non gouvernés | Actions tierces **épinglées par SHA** de commit, images d'outils **par digest**, Kyverno/kind épinglés | `uses: ...@<sha> # vX.Y.Z` |
| **CICD-SEC-9** Intégrité des artefacts | Image signée (Cosign), SBOM attesté, vérification à l'admission (Kyverno `ImageValidatingPolicy`), déploiement par digest | Job *Build, scan, SBOM, signature* ; test négatif staging |
| **CICD-SEC-10** Journalisation / visibilité | Rapports SARIF centralisés (onglet Security), artefacts conservés, résumés de jobs, **OpenSSF Scorecard** hebdomadaire | Security → Code scanning ; scorecard.dev |

## Mesure avant / après (zizmor)

| | Avant Phase 5 | Après Phase 5 |
|---|---|---|
| Actions non épinglées | 27 | 0 |
| Identifiants persistés (artipacked) | 10 | 0 |
| Injection de template | 1 | 0 |
| Écriture GITHUB_ENV non validée | 2 | 0 (digest validé, exception documentée) |
| Trigger dangereux `workflow_run` | 1 | 0 (garde-fou, exception documentée) |
| **Total haut + moyen** | **41** | **0** |

## Mise en place côté GitHub (à faire une fois)

1. **Commits signés (Windows, clé SSH)** :
   ```powershell
   ssh-keygen -t ed25519 -f $HOME\.ssh\id_ed25519_signing
   git config --global gpg.format ssh
   git config --global user.signingkey "$HOME\.ssh\id_ed25519_signing.pub"
   git config --global commit.gpgsign true
   ```
   Puis GitHub → Settings → *SSH and GPG keys* → **New SSH key** → type **Signing Key** → coller le `.pub`.
2. **Ruleset** : dépôt → Settings → Rules → Rulesets → *New ruleset* → **Import a ruleset** →
   `deploy/github/ruleset-main.json`.
3. **Signalement privé** : Settings → Security → *Private vulnerability reporting* → Enable.
4. **Dependabot alerts** + **secret scanning push protection** : Settings → Security → activer.

À partir de là, on travaille par **branche + Pull Request** :
```powershell
git switch -c ma-fonctionnalite
# ... modifications, commit ...
git push -u origin ma-fonctionnalite
# puis ouvrir la PR sur GitHub et fusionner quand tous les checks sont verts
```

## Perspectives
- Secrets applicatifs centralisés : HashiCorp Vault ou SOPS pour les environnements réels.
- Runners auto-hébergés : à éviter ; sinon éphémères (ARC) et isolés par job.
- `step-security/harden-runner` pour filtrer le trafic sortant des jobs.

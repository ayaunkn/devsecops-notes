# Scénario de démonstration (soutenance, environ 10 min)

**Message à faire passer :** « un développeur introduit une faille, le pipeline la bloque
automatiquement, on corrige, et seule la version sûre et signée arrive en staging. »

## Préparation (avant la soutenance)
- Le dernier run de `main` est entièrement vert (CI, Security, Container, Deploy staging, Scorecard).
- La règle *Protection de main* est active : Settings → Rules → Rulesets.
- Les commits sont signés. `git log -1 --format=%G?` ne doit pas afficher `N` après un commit
  (mise en place : [SECURITE-CHAINE-CICD.md](SECURITE-CHAINE-CICD.md)).
- Des onglets sont ouverts : Actions, la PR #19 (répétition terminée), le dernier run *Deploy staging + DAST*
  et le tableau de bord (artefact *Metrics*).
- L'application tourne en local : `docker compose up -d --build`, puis http://localhost:8000.
- Le hook pre-commit, s'il est installé, ne gêne pas : il contrôle les secrets et le lint, pas les injections.

**Gestion du temps.** Attentes mesurées le 25/12/2026 : blocage 1 à 2 min, correction 3 à 4 min, livraison
6 min 40. Faire les étapes 1 et 2 en direct, puis montrer les étapes 3 et 4 sur la PR #19, déjà livrée.

## Étape 1 : la faille (2 min)
Prendre un **nouveau nom de branche** à chaque démonstration (`demo/faille-3`, `demo/faille-4`…).
```powershell
git switch main
git pull
git switch -c demo/faille-3
Copy-Item demo\diag_vulnerable.py app\diag.py
git add app/diag.py
git commit -m "Ajout diagnostic DNS rapide"
git push -u origin demo/faille-3
```
Sur GitHub, ouvrir la **Pull Request** `demo/faille-3` → `main`.

Ce qu'il faut montrer : le code `subprocess.run(f"nslookup {host}", shell=True)`.
Une requête `?host=example.com;cat /etc/passwd` exécuterait une commande sur le serveur (**OWASP A03 Injection**).

## Étape 2 : le pipeline bloque (3 min)
- Le job **SAST (Semgrep + Bandit)** est rouge ❌ : Semgrep signale 3 erreurs, et Bandit la règle
  `B602 subprocess_popen_with_shell_equals_true`, sévérité **High**.
- Le job **Lint + tests unitaires** est rouge aussi : un test vérifie que l'injection est refusée.
- GitHub affiche **Merging is blocked**.
- Les alertes apparaissent dans la conversation de la PR, sur la ligne fautive.
- Point clé : rien n'est publié, signé ni déployé, puisque cela n'arrive qu'après la fusion sur `main`.

## Étape 3 : la correction (2 min)
```powershell
git checkout main -- app/diag.py     # on reprend la version sécurisée (liste blanche + socket)
Add-Content docs\JOURNAL-DEMO.md "- Nouvelle demonstration : injection bloquee, puis corrigee."
git add app/diag.py docs/JOURNAL-DEMO.md
git commit -m "Correction de l'injection de commande"
git push
```
- La ligne ajoutée au journal évite une PR vide : la correction annule exactement la faille.
- Les checks repassent au vert ✅ et les alertes se ferment seules.
- Fusionner avec **Squash and merge**. Un commit non signé bloque la fusion ; pour signer toute la branche :
  `git rebase --force-rebase -S main`, puis `git push --force-with-lease`.
- Montrer la version sécurisée : validation par regex et aucune commande shell.

## Étape 4 : livraison sûre (3 min)
- Sur `main` : **Container** construit, scanne, génère le SBOM et **signe** l'image.
- **Deploy staging + DAST** : Kyverno vérifie la signature, les tests négatifs sont refusés, puis ZAP
  analyse l'application avec un compte connecté.
- Montrer le résumé du job : `✅ Image signée acceptée et déployée`, et le rapport ZAP (0 FAIL).
- Relancer **Metrics** (*Run workflow*) : le compteur « Livraisons bloquées » a augmenté.

## Variante : dépendance vulnérable (SCA)
Dans `requirements.txt`, ajouter `requests==2.19.0`, pousser sur une branche puis ouvrir une PR.
→ **Trivy** bloque (CVE-2018-18074, HIGH, correctif disponible).

## Variante : secret committé
Créer un fichier avec un faux jeton `ghp_...` (36 caractères).
→ Le **hook pre-commit Gitleaks** refuse le commit en local. Si on force avec `--no-verify`, le job *Secrets* bloque la PR.

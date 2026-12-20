# Scénario de démonstration (soutenance, environ 10 min)

**Message à faire passer :** « un développeur introduit une faille, le pipeline la bloque
automatiquement, on corrige, et seule la version sûre et signée arrive en staging. »

## Préparation (avant la soutenance)
- Le dernier run de `main` est entièrement vert (CI, Security, Container, Deploy staging, Scorecard).
- Des onglets sont ouverts : Actions, Pull requests, Security → Code scanning, et le tableau de bord (artefact *Metrics*).
- Optionnel : désactiver le hook pre-commit pour la démo (`pre-commit uninstall`). Sinon, montrer d'abord qu'il bloque en local.

## Étape 1 : la faille (2 min)
```powershell
git switch main
git pull
git switch -c demo/faille
Copy-Item demo\diag_vulnerable.py app\diag.py
git add app/diag.py
git commit -m "Ajout diagnostic DNS (rapide)"
git push -u origin demo/faille
```
Sur GitHub, ouvrir la **Pull Request** `demo/faille` → `main`.

Ce qu'il faut montrer : le code `subprocess.run(f"nslookup {host}", shell=True)`.
Une requête `?host=example.com;cat /etc/passwd` exécuterait une commande sur le serveur (**OWASP A03 Injection**).

## Étape 2 : le pipeline bloque (3 min)
- Le job **SAST (Semgrep + Bandit)** est rouge ❌ : `B602 subprocess_popen_with_shell_equals_true`, Severity **High**.
- Grâce au ruleset, le bouton **Merge est bloqué** (check requis en échec).
- L'alerte apparaît dans l'onglet *Security* et dans la conversation de la PR.
- Point clé : rien n'est construit, signé ni déployé, puisque Container et Deploy ne tournent qu'après la fusion sur `main`.

## Étape 3 : la correction (2 min)
```powershell
git checkout main -- app/diag.py     # on reprend la version sécurisée (liste blanche + socket)
git commit -m "Correction : suppression de l'injection de commande"
git push
```
- Les checks de la PR repassent au vert ✅. Fusionner la PR.
- Montrer la version sécurisée : validation par regex et aucune commande shell.

## Étape 4 : livraison sûre (3 min)
- Sur `main` : **Container** construit, scanne, génère le SBOM et **signe** l'image.
- **Deploy staging + DAST** : Kyverno vérifie la signature, les tests négatifs sont refusés, puis ZAP s'exécute.
- Montrer le résumé du job : `✅ Image signée acceptée et déployée`, et le rapport ZAP.
- Relancer **Metrics** (*Run workflow*) : le compteur « Livraisons bloquées » a augmenté de 1.

## Variante : dépendance vulnérable (SCA)
Dans `requirements.txt`, ajouter `requests==2.19.0`, pousser sur une branche puis ouvrir une PR.
→ **Trivy** bloque (CVE-2018-18074, HIGH, correctif disponible).

## Variante : secret committé
Créer un fichier avec un faux jeton `ghp_...` (36 caractères).
→ Le **hook pre-commit Gitleaks** refuse le commit en local. Si on force avec `--no-verify`, le job *Secrets* bloque la PR.

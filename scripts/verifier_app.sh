#!/usr/bin/env bash
# Vérifie une application déployée puis crée le jeton utilisé par le scan ZAP connecté.
# Usage : verifier_app.sh <url> <fichier où écrire le jeton>
set -euo pipefail

URL=$1
TOKEN_FILE=$2
JSON='Content-Type: application/json'

for _ in $(seq 1 30); do curl -fs "$URL/health" && break; sleep 2; done

# sans jeton, l'API doit refuser
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$URL/api/notes")
[ "$CODE" = 401 ] || { echo "❌ /api/notes sans jeton : $CODE au lieu de 401"; exit 1; }

# compte jetable : mot de passe aléatoire, base détruite à la fin du job
BODY=$(jq -n --arg p "$(openssl rand -hex 16)" '{username: "compte-zap", password: $p}')
curl -fsS -o /dev/null -X POST "$URL/api/register" -H "$JSON" -d "$BODY"
(umask 077; curl -fsS -X POST "$URL/api/token" -H "$JSON" -d "$BODY" | jq -er .token > "$TOKEN_FILE")
AUTH="Authorization: Bearer $(cat "$TOKEN_FILE")"
curl -fsS -X POST "$URL/api/notes" -H "$JSON" -H "$AUTH" -d '{"title":"note de test"}'
curl -fsS "$URL/api/notes" -H "$AUTH" | jq -e 'any(.title == "note de test")' > /dev/null
echo "✅ Accès anonyme refusé, connexion et création de note vérifiées"

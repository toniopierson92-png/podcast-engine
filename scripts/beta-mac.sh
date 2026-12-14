#!/usr/bin/env bash
# Bêta privée sur le Mac : serveur réel sur le Wi-Fi + appli Expo pour le téléphone.
# Usage : scripts/beta-mac.sh            (depuis le dossier podcast-engine, .env rempli)
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PY:-python3}"
DATA="server_data"
PORT="${PORT:-8000}"
IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo 127.0.0.1)"

command -v node >/dev/null || { echo "Node.js est nécessaire (https://nodejs.org)."; exit 1; }
mkdir -p "$DATA"

# 1. Le compte de Tony (formule Premium), créé une seule fois ; le jeton reste dans server_data/.
if [ ! -s "$DATA/beta_token" ]; then
  "$PY" -m podcast_engine create-user --name Tony --plan premium --data-dir "$DATA" \
    | sed -n 's/.*affiché) : //p' > "$DATA/beta_token"
  chmod 600 "$DATA/beta_token"
fi
UID_LINE=$("$PY" - <<PYEOF
from podcast_engine.server.db import Database
db = Database("$DATA/podcast.db")
row = db._one("SELECT id FROM users WHERE name='Tony' ORDER BY created_at LIMIT 1")
print(row["id"])
PYEOF
)

# 2. Les épisodes déjà générés (et payés) remplissent le feed, une seule fois.
if [ ! -f "$DATA/.imported" ] && ls -d output/*/ >/dev/null 2>&1; then
  "$PY" -m podcast_engine import-episodes output/*/ --user-id "$UID_LINE" --data-dir "$DATA" || true
  touch "$DATA/.imported"
fi

# 3. Le serveur, accessible depuis le téléphone sur le même Wi-Fi.
if ! curl -s "http://127.0.0.1:$PORT/health" >/dev/null; then
  nohup "$PY" -m podcast_engine serve --host 0.0.0.0 --port "$PORT" --data-dir "$DATA" > "$DATA/server.log" 2>&1 &
  sleep 3
fi

echo
echo "Serveur : http://$IP:$PORT"
echo "Jeton   : (dans $DATA/beta_token)"
echo

# 4. L'appli : Expo Go sur le téléphone scanne le QR code affiché.
cd app
[ -d node_modules ] || npm install --no-audit --no-fund
npx expo start --lan

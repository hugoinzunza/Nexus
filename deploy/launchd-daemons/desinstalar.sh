#!/bin/bash
# Vuelve los servicios de NexUX a LaunchAgents. Requiere sudo.
set -euo pipefail
USUARIO="hugh"; UID_USUARIO="$(id -u "$USUARIO")"
AGENTES="/Users/$USUARIO/Library/LaunchAgents"
RESPALDO="$AGENTES/desactivados-por-daemon"
ETIQUETAS=(com.hugo.nexux-lab-canonical com.hugo.nexux-shadow-exit
           com.hugo.nexux-candle-shadow com.hugo.nexux-cost-telemetry
           com.hugo.nexux-command-center cl.nexux.trading-intelligence-prospective)
[ "$(id -u)" -eq 0 ] || { echo "Córrelo con sudo."; exit 1; }
for e in "${ETIQUETAS[@]}"; do
  echo "== $e"
  launchctl bootout "system/$e" 2>/dev/null || true
  rm -f "/Library/LaunchDaemons/$e.plist"
  for _ in $(seq 1 30); do
    launchctl print "system/$e" >/dev/null 2>&1 || break; sleep 1
  done
  if [ -f "$RESPALDO/$e.plist" ]; then
    sudo -u "$USUARIO" mv "$RESPALDO/$e.plist" "$AGENTES/$e.plist"
    launchctl bootstrap "gui/$UID_USUARIO" "$AGENTES/$e.plist" 2>/dev/null \
      || echo "   (se cargará al próximo inicio de sesión)"
  fi
done

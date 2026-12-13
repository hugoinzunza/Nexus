#!/bin/bash
# Pasa los servicios de NexUX de LaunchAgents (arrancan al INICIAR SESIÓN) a
# LaunchDaemons (arrancan al ENCENDER, sin sesión). Requiere sudo.
#
# Por qué: el 11-dic-2026 macOS instaló una actualización de noche y reinició.
# Con FileVault activo no hay inicio de sesión automático, así que los agentes
# no arrancaron hasta que alguien abrió sesión: 36,7 h sin observadores.
#
# Uso:  sudo ./instalar.sh        Vuelta atrás:  sudo ./desinstalar.sh
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
USUARIO="hugh"; UID_USUARIO="$(id -u "$USUARIO")"
AGENTES="/Users/$USUARIO/Library/LaunchAgents"
RESPALDO="$AGENTES/desactivados-por-daemon"
DESTINO="/Library/LaunchDaemons"
ETIQUETAS=(com.hugo.nexux-lab-canonical com.hugo.nexux-shadow-exit
           com.hugo.nexux-candle-shadow com.hugo.nexux-cost-telemetry
           com.hugo.nexux-command-center cl.nexux.trading-intelligence-prospective)

[ "$(id -u)" -eq 0 ] || { echo "Córrelo con sudo."; exit 1; }
for e in "${ETIQUETAS[@]}"; do plutil -lint "$AQUI/$e.plist" >/dev/null; done
sudo -u "$USUARIO" mkdir -p "$RESPALDO"

for e in "${ETIQUETAS[@]}"; do
  echo "== $e"
  # 1) Se detiene el agente y se saca su plist de LaunchAgents. Si quedara ahí,
  #    al próximo inicio de sesión correría una SEGUNDA copia junto al daemon,
  #    y dos observadores escribiendo el mismo archivo corrompen la cohorte.
  launchctl bootout "gui/$UID_USUARIO/$e" 2>/dev/null || true
  [ -f "$AGENTES/$e.plist" ] && mv "$AGENTES/$e.plist" "$RESPALDO/$e.plist"
  # 2) Se espera a que el proceso anterior termine de verdad antes de arrancar
  #    el nuevo.
  for _ in $(seq 1 30); do
    launchctl print "gui/$UID_USUARIO/$e" >/dev/null 2>&1 || break; sleep 1
  done
  # 3) Se instala y arranca el daemon.
  launchctl bootout "system/$e" 2>/dev/null || true
  install -o root -g wheel -m 644 "$AQUI/$e.plist" "$DESTINO/$e.plist"
  launchctl bootstrap system "$DESTINO/$e.plist"
done

sleep 5
echo; echo "Estado:"
for e in "${ETIQUETAS[@]}"; do
  pid="$(launchctl print "system/$e" 2>/dev/null | awk '/^\tpid = /{print $3}')"
  echo "  $e → pid ${pid:-NO CORRE}"
done
curl -s -o /dev/null -w "  command center :8812 → HTTP %{http_code}\n" --max-time 15 http://127.0.0.1:8812/ || true

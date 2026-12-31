#!/usr/bin/env bash
# Attend la fin de l'evolution, envoie le rapport au relais, puis supprime le pod RunPod (plus de facturation).
#   curl -sL https://raw.githubusercontent.com/CLATASOFT/graine/main/finir.sh | ILE=<identifiant> bash
set -uo pipefail
ILE=${ILE:?"donne ILE=<identifiant hexadecimal>"}
cd /workspace/graine 2>/dev/null || cd ~/graine
if [ -z "${GRAINE_DETACHE:-}" ]; then
  git pull -q || true
  echo "Acces RunPod depuis le pod :"; runpodctl get pod "${RUNPOD_POD_ID:-?}" 2>&1 | tail -n 3
  ILE=$ILE GRAINE_DETACHE=1 nohup setsid bash "$PWD/finir.sh" > finir.log 2>&1 < /dev/null &
  echo "OK : a la fin du calcul, le rapport part sur le relais puis le pod se supprime. Suivi : $PWD/finir.log"
  exit 0
fi
debut=$(date +%s)
while pgrep -f "environnement/(prepare|evolve).py" >/dev/null; do
  if [ $(( $(date +%s) - debut )) -gt 18000 ]; then echo "Plus de 5 h : on arrete quand meme."; break; fi
  sleep 60
done
date; echo "Calcul termine. Envoi du rapport."
for i in 1 2 3 4 5 6 7 8 9 10; do
  python3 environnement/rapport.py "$ILE" && break
  sleep 60
done
date; echo "Suppression du pod ${RUNPOD_POD_ID:-?}"
runpodctl remove pod "$RUNPOD_POD_ID" || runpodctl pod delete "$RUNPOD_POD_ID" \
  || runpodctl stop pod "$RUNPOD_POD_ID" || runpodctl pod stop "$RUNPOD_POD_ID"

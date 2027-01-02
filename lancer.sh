#!/usr/bin/env bash
# Lance une ile locale de la graine sur une machine GPU (ex. un pod RunPod PyTorch).
#   curl -sL https://raw.githubusercontent.com/CLATASOFT/graine/main/lancer.sh | bash
# Options (variables) : GEN=3 generations, ENFANTS=7, BUDGET=293 s, PRIX=2.2 $/h, MO=509 Mo de FineWeb-Edu.
# Mode local : aucune graine etrangere n'est executee, rien n'est publie.
# Tout tourne detache du terminal : une coupure de connexion n'arrete rien. Relancer reprend.
set -euo pipefail
GEN=${GEN:-3}; ENFANTS=${ENFANTS:-7}; BUDGET=${BUDGET:-293}; PRIX=${PRIX:-2.2}; MO=${MO:-509}
GRAINE=${GRAINE:-graine}; ILE=${ILE:-}; CHERCHEURS=${CHERCHEURS:-aleatoire,memo}   # ILE=<hex> : a la fin, rapport sur le relais puis suppression du pod (finir.sh)
cd /workspace 2>/dev/null || cd ~
[ -d graine ] || git clone -q https://github.com/CLATASOFT/graine.git
cd graine
git pull -q || true

if [ -z "${GRAINE_DETACHE:-}" ]; then
  if pgrep -f "environnement/(prepare|evolve).py" >/dev/null; then
    echo "Deja en cours. Suivi :"
  else
    GRAINE_DETACHE=1 GRAINE=$GRAINE ILE=$ILE CHERCHEURS=$CHERCHEURS GEN=$GEN ENFANTS=$ENFANTS BUDGET=$BUDGET PRIX=$PRIX MO=$MO \
      nohup setsid bash "$PWD/lancer.sh" > lancement.log 2>&1 < /dev/null &
    echo "Lance en arriere-plan : fermer l'onglet ou perdre la connexion n'arrete rien."
  fi
  if [ -n "$ILE" ]; then
    K=$(tr '\0' '\n' < /proc/1/environ 2>/dev/null | grep -c '^RUNPOD_API_KEY=' || true)
    echo "Arret automatique a la fin : cle RunPod $([ "${K:-0}" -gt 0 ] && echo presente || echo ABSENTE)"
  fi
  echo "Suivi : tail -f $PWD/lancement.log   |   Tableau : $PWD/archive/tableau.html"
  sleep 2; exec tail -n 30 -f lancement.log
fi

# A la fin, quoi qu'il arrive (meme en cas d'erreur) : rapport sur le relais puis suppression du pod.
trap '[ -n "$ILE" ] && ILE=$ILE GRAINE_DETACHE=1 bash finir.sh' EXIT
python -c "import torch; print('torch', torch.__version__, '| GPU :', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'AUCUN')"
pip install -q numpy datasets
if [ ! -f donnees/train.bin ]; then
  rm -rf donnees                       # preparation interrompue : on recommence proprement
  python environnement/prepare.py --fineweb "$MO" || [ -f donnees/train.bin ]   # plantage a la fermeture : sans gravite si les fichiers sont ecrits
fi
python environnement/evolve.py --graine "$GRAINE" --generations "$GEN" --enfants "$ENFANTS" --budget "$BUDGET" \
  --chercheurs "$CHERCHEURS" --prix-heure "$PRIX" --oui
echo "TERMINE. Meilleure graine : $(cat archive/meilleure.txt 2>/dev/null)"

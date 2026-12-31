#!/usr/bin/env bash
# Lance une ile locale de la graine sur une machine GPU (ex. un pod RunPod PyTorch).
#   curl -sL https://raw.githubusercontent.com/CLATASOFT/graine/main/lancer.sh | bash
# Options (variables) : GEN=3 generations, ENFANTS=7, BUDGET=293 s, PRIX=2.2 $/h, MO=509 Mo de FineWeb-Edu.
# Mode local : aucune graine etrangere n'est executee, rien n'est publie.
set -euo pipefail
GEN=${GEN:-3}; ENFANTS=${ENFANTS:-7}; BUDGET=${BUDGET:-293}; PRIX=${PRIX:-2.2}; MO=${MO:-509}
cd /workspace 2>/dev/null || cd ~
[ -d graine ] || git clone -q https://github.com/CLATASOFT/graine.git
cd graine
python -c "import torch; print('torch', torch.__version__, '| GPU :', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'AUCUN')"
pip install -q numpy datasets
[ -f donnees/val.bin ] || python environnement/prepare.py --fineweb "$MO"
nohup python environnement/evolve.py --generations "$GEN" --enfants "$ENFANTS" --budget "$BUDGET" \
  --chercheur aleatoire --prix-heure "$PRIX" --oui > evolution.log 2>&1 &
echo "Evolution lancee en arriere-plan (fermer l'onglet ne l'arrete pas)."
echo "Suivi : tail -f ~/graine/evolution.log  ou  /workspace/graine/evolution.log"
echo "Tableau : archive/tableau.html (explorateur de fichiers JupyterLab)."
sleep 3; tail -n 20 -f evolution.log

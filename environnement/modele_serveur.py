"""Serveur de modele : la seule partie de la mesure qui execute le code d'une graine.

Lance par mesure.py dans un processus a part (dans le conteneur quand JUGE_DOCKER_IMAGE est defini).
Il ne recoit que les octets d'entree et renvoie les logits : il ne voit jamais l'octet a predire,
ni le fichier du texte de mesure. Protocole binaire sur stdin/stdout :
  requete : B, T (int32) puis B*T octets ; B = 0 termine.
  reponse : B, T, V (int32) puis B*T*V float32 ; V = 0 signale une erreur, suivie d'un message.
"""
import argparse
import importlib.util
import struct
import sys

import numpy as np
import torch


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--graine", required=True)
    a.add_argument("--modele", required=True)
    o = a.parse_args()
    entree, sortie = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr   # tout print de la graine part sur stderr, jamais dans le protocole
    try:
        spec = importlib.util.spec_from_file_location("grow_mesure", f"{o.graine}/grow.py")
        grow = importlib.util.module_from_spec(spec)
        sys.path.insert(0, o.graine)
        spec.loader.exec_module(grow)
        etat = torch.load(o.modele, map_location="cpu", weights_only=False)
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        m = grow.construire(etat["genes"], etat["vocab"])
        m.load_state_dict(etat["poids"])
        m = m.to(dev).eval()
        n_param = sum(p.numel() for p in m.parameters())
        sortie.write(struct.pack("<iii", etat["genes"]["contexte"], etat["vocab"], n_param))
        sortie.flush()
    except Exception as e:
        msg = f"{e.__class__.__name__}: {e}".encode()[:2000]
        sortie.write(struct.pack("<iii", 0, 0, len(msg)) + msg)
        sortie.flush()
        return
    while True:
        tete = entree.read(8)
        if len(tete) < 8:
            return
        B, T = struct.unpack("<ii", tete)
        if B == 0:
            return
        x = np.frombuffer(entree.read(B * T), dtype=np.uint8).reshape(B, T).astype(np.int64)
        try:
            with torch.no_grad():
                logits = m(torch.from_numpy(x).to(dev)).float().cpu().numpy()
            b, t, v = logits.shape
            sortie.write(struct.pack("<iii", b, t, v) + np.ascontiguousarray(logits, dtype=np.float32).tobytes())
        except Exception as e:
            msg = f"{e.__class__.__name__}: {e}".encode()[:2000]
            sortie.write(struct.pack("<iii", B, T, 0) + struct.pack("<i", len(msg)) + msg)
            sortie.flush()
            return
        sortie.flush()


if __name__ == "__main__":
    main()

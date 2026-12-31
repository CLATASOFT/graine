"""Mesure d'un modele pousse : bits par octet sur le texte de mesure (selection) et sur le texte de
controle cache, plus un test de causalite. Lance par le juge. Derniere ligne de sortie : un JSON.

Ce processus garde les textes et les octets a predire ; il n'execute jamais le code de la graine.
Le modele tourne dans modele_serveur.py, un processus a part (dans le conteneur si JUGE_DOCKER_IMAGE
est defini) qui ne recoit que les octets d'entree : une graine ne peut ni lire la reponse attendue,
ni ouvrir le fichier du texte de mesure.
"""
import argparse
import json
import math
import os
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
OCTETS_MESURES = 1 << 20   # 1 Mo de texte jamais vu, toujours le meme


class Rejet(Exception):
    pass


class Modele:
    def __init__(self, graine, modele):
        image = os.environ.get("JUGE_DOCKER_IMAGE")
        graine, modele = Path(graine).resolve(), Path(modele).resolve()
        if image:
            cmd = ["docker", "run", "-i", "--rm", "--network", "none", "--gpus", "all",
                   "-v", f"{ICI}:/env:ro", "-v", f"{graine}:/graine:ro", "-v", f"{modele}:/modele.pt:ro",
                   image, "python", "/env/modele_serveur.py", "--graine", "/graine", "--modele", "/modele.pt"]
        else:
            cmd = [sys.executable, str(ICI / "modele_serveur.py"), "--graine", str(graine), "--modele", str(modele)]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        T, V, n = struct.unpack("<iii", self._lire(12))
        if T == 0:
            raise Rejet("modele impossible a charger : " + self._lire(n).decode(errors="ignore"))
        self.T, self.V, self.parametres = T, V, n

    def _lire(self, n):
        b = self.p.stdout.read(n)
        if len(b) < n:
            raise Rejet("le serveur de modele s'est arrete")
        return b

    def logits(self, x):
        B, T = x.shape
        self.p.stdin.write(struct.pack("<ii", B, T) + x.astype(np.uint8).tobytes())
        self.p.stdin.flush()
        b, t, v = struct.unpack("<iii", self._lire(12))
        if v == 0:
            (n,) = struct.unpack("<i", self._lire(4))
            raise Rejet("erreur du modele : " + self._lire(n).decode(errors="ignore"))
        if (b, t, v) != (B, T, self.V):
            raise Rejet(f"forme de sortie {(b, t, v)} au lieu de {(B, T, self.V)}")
        return np.frombuffer(self._lire(b * t * v * 4), dtype=np.float32).reshape(b, t, v)

    def fermer(self):
        try:
            self.p.stdin.write(struct.pack("<ii", 0, 0))
            self.p.stdin.close()
            self.p.wait(timeout=61)
        except Exception:
            self.p.kill()


def entropie_croisee(logits, y):
    m = logits.max(axis=-1, keepdims=True)
    lse = np.log(np.exp(logits - m).sum(axis=-1)) + m[..., 0]
    vrai = np.take_along_axis(logits, y[..., None], axis=-1)[..., 0]
    return float((lse - vrai).sum())


def bpb(mod, chemin, octets, verifier_causalite):
    T, V = mod.T, mod.V
    data = np.memmap(chemin, dtype=np.uint8, mode="r")
    n = min(len(data) - 1, octets) // T
    if n < 1:
        raise Rejet("texte de mesure trop court")
    total, compte = 0.0, 0
    rng = np.random.default_rng(7)
    for i in range(0, n, 16):
        deb = np.arange(i, min(i + 16, n)) * T
        x = np.stack([data[d:d + T] for d in deb]).astype(np.int64)
        y = np.stack([data[d + 1:d + T + 1] for d in deb]).astype(np.int64)
        lg = mod.logits(x)
        if i == 0 and verifier_causalite:
            # Changer la fin de la sequence ne doit pas changer les predictions du debut.
            t = T // 2
            x2 = x.copy()
            x2[:, t:] = rng.integers(0, V, size=x2[:, t:].shape)
            if not np.allclose(lg[:, :t], mod.logits(x2)[:, :t], atol=1e-3, rtol=1e-3):
                raise Rejet("modele non causal (il regarde le futur)")
        total += entropie_croisee(lg.astype(np.float64), y)
        compte += y.size
    r = total / compte / math.log(2)
    if not math.isfinite(r):
        raise Rejet("score non fini")
    return r


def mesurer(graine, modele, val, controle, octets):
    mod = Modele(graine, modele)
    try:
        res = {"ok": True, "bpb": bpb(mod, val, octets, True), "parametres": mod.parametres}
        if controle:
            res["bpb_controle"] = bpb(mod, controle, octets, False)
        return res
    finally:
        mod.fermer()


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--graine", required=True)
    a.add_argument("--modele", required=True)
    a.add_argument("--val", required=True)
    a.add_argument("--controle")
    a.add_argument("--octets", type=int, default=OCTETS_MESURES)
    o = a.parse_args()
    try:
        r = mesurer(o.graine, o.modele, o.val, o.controle, o.octets)
    except Rejet as e:
        r = {"ok": False, "raison": str(e)}
    except Exception as e:
        r = {"ok": False, "raison": f"mesure impossible : {e.__class__.__name__}: {e}"}
    print(json.dumps(r))

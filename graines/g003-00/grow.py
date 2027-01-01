"""grow.py - la croissance : fait pousser un modele de langage a partir de la graine.

Contrat avec le juge (voir genome.md) :
  python grow.py --donnees train.bin --sortie modele.pt --budget SECONDES --vocab V
                 [--arret SECONDES] [--reprendre etat.pt]
  construire(genes, vocab) -> module ; module(idx[B,T]) -> logits [B,T,V]
Loi : tout nombre ecrit ici est premier ; 0 et 1 sont la forme du code.
"""
import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ICI = Path(__file__).resolve().parent


def ratio(g):
    return g[0] / g[1]


def lire_genes():
    return json.loads((ICI / "genes.json").read_text())


class Bloc(nn.Module):
    def __init__(self, d, tetes, mlp):
        super().__init__()
        self.tetes = tetes
        self.n1 = nn.LayerNorm(d)
        self.qkv = nn.Linear(d, 3 * d)
        self.proj = nn.Linear(d, d)
        self.n2 = nn.LayerNorm(d)
        self.mlp = nn.Sequential(nn.Linear(d, mlp * d), nn.GELU(), nn.Linear(mlp * d, d))

    def forward(self, x):
        B, T, D = x.shape
        q, k, v = self.qkv(self.n1(x)).split(D, dim=-1)
        forme = (B, T, self.tetes, D // self.tetes)
        q, k, v = (t.view(*forme).transpose(1, 2) for t in (q, k, v))
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        x = x + self.proj(y.transpose(1, 2).reshape(B, T, D))
        return x + self.mlp(self.n2(x))


class Modele(nn.Module):
    def __init__(self, genes, vocab):
        super().__init__()
        d = genes["tetes"] * genes["dim_tete"]
        self.tok = nn.Embedding(vocab, d)
        self.pos = nn.Embedding(genes["contexte"], d)
        self.blocs = nn.ModuleList(
            [Bloc(d, genes["tetes"], genes["mlp"]) for _ in range(genes["couches"])]
        )
        self.nf = nn.LayerNorm(d)
        self.tete = nn.Linear(d, vocab, bias=False)
        self.tete.weight = self.tok.weight

    def forward(self, idx):
        T = idx.shape[1]
        x = self.tok(idx) + self.pos(torch.arange(T, device=idx.device))
        for bloc in self.blocs:
            x = bloc(x)
        return self.tete(self.nf(x))


def construire(genes, vocab):
    return Modele(genes, vocab)


def texte_de_la_graine():
    """Le germe : l'ADN de la graine, en octets."""
    morceaux = []
    for f in sorted(ICI.iterdir()):
        if f.suffix in (".py", ".md", ".json"):
            morceaux.append(f.read_bytes())
    return np.frombuffer(b"\n".join(morceaux), dtype=np.uint8)


def lot(source, n, T, rng):
    debuts = rng.integers(0, len(source) - T - 1, size=n)
    x = np.stack([source[i : i + T] for i in debuts]).astype(np.int64)
    y = np.stack([source[i + 1 : i + T + 1] for i in debuts]).astype(np.int64)
    return x, y


def croitre(donnees, sortie, budget, vocab, arret=None, reprendre=None):
    """Pousse pendant `budget` secondes. Avec `arret`, s'arrete plus tot et sauve l'etat complet,
    que `reprendre` recharge pour finir la croissance comme si elle n'avait jamais ete interrompue."""
    g = lire_genes()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(g["hasard"])
    rng = np.random.default_rng(g["hasard"])

    train = np.memmap(donnees, dtype=np.uint8, mode="r")
    T = g["contexte"]
    germe = texte_de_la_graine()
    while len(germe) < T + T:
        germe = np.concatenate([germe, germe])

    m = construire(g, vocab).to(dev)
    n_param = sum(p.numel() for p in m.parameters())
    print(f"parametres: {n_param:,}  appareil: {dev}", flush=True)
    lr_base = ratio(g["lr"])
    opt = torch.optim.AdamW(
        m.parameters(), lr=lr_base,
        betas=(ratio(g["beta1"]), ratio(g["beta2"])), weight_decay=ratio(g["wd"]),
    )
    n_germe = min(g["lignes_germe"], g["lot"])
    n_monde = g["lot"] - n_germe

    pas, ecoule = 0, 0.0
    if reprendre:
        etat = torch.load(reprendre, map_location="cpu", weights_only=False)
        m.load_state_dict(etat["poids"])
        opt.load_state_dict(etat["opt"])
        pas, ecoule = etat["pas"], etat["ecoule"]
        rng.bit_generator.state = etat["rng"]
        torch.set_rng_state(etat["rng_torch"])
    t0 = time.time() - ecoule
    fin = budget if arret is None else min(arret, budget)
    while True:
        f = (time.time() - t0) / budget
        if time.time() - t0 >= fin:
            break
        lr = lr_base * min(1, (pas + 1) / g["echauffement"]) * (math.cos(math.pi * f) + 1) / 2
        for groupe in opt.param_groups:
            groupe["lr"] = lr
        xa, ya = lot(train, n_monde, T, rng)
        if n_germe:
            xb, yb = lot(germe, n_germe, T, rng)
            xa, ya = np.concatenate([xa, xb]), np.concatenate([ya, yb])
        x = torch.from_numpy(xa).to(dev)
        y = torch.from_numpy(ya).to(dev)
        with torch.autocast(device_type=dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            logits = m(x)
        perte = F.cross_entropy(logits.float().view(-1, vocab), y.view(-1))
        opt.zero_grad(set_to_none=True)
        perte.backward()
        torch.nn.utils.clip_grad_norm_(m.parameters(), ratio(g["coupe"]))
        opt.step()
        pas += 1
        if pas % g["journal"] == 0:
            bpb = perte.item() / math.log(2)
            print(f"pas {pas}  bpb_train {bpb:.4f}  lr {lr:.2e}  t {time.time() - t0:.0f}s", flush=True)

    torch.save({"genes": g, "vocab": vocab, "poids": m.state_dict(), "opt": opt.state_dict(),
                "pas": pas, "ecoule": time.time() - t0, "rng": rng.bit_generator.state,
                "rng_torch": torch.get_rng_state()}, sortie)
    print(f"{'pause' if fin < budget else 'fin'}: {pas} pas en {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--donnees", required=True)
    a.add_argument("--sortie", required=True)
    a.add_argument("--budget", type=float, required=True)
    a.add_argument("--vocab", type=int, required=True)
    a.add_argument("--arret", type=float, help="secondes ecoulees apres lesquelles sauver et s'arreter")
    a.add_argument("--reprendre", help="etat sauve par un --arret precedent")
    o = a.parse_args()
    croitre(o.donnees, o.sortie, o.budget, o.vocab, o.arret, o.reprendre)

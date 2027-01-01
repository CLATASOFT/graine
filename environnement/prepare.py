"""Prepare le sol, en octets : entrainement (train.bin), texte de mesure qui sert a la selection (val.bin),
et texte de controle cache (test.bin), jamais utilise pour choisir les graines : il detecte une lignee
qui s'adapte au texte de mesure au lieu de vraiment progresser.

  python environnement/prepare.py --fineweb 1009      # 1009 Mo de FineWeb-Edu (pip install datasets)
  python environnement/prepare.py --local DOSSIER     # tes propres fichiers texte

Le texte de mesure est mis de cote une fois pour toutes et ne change plus : sinon les scores
de deux generations ne sont plus comparables.
"""
import argparse
from pathlib import Path

PART_MESURE = 0.01     # 1 % du texte, au moins 2 Mo, pour la mesure


def ecrire(octets, sortie):
    sortie.mkdir(parents=True, exist_ok=True)
    if (sortie / "val.bin").exists():
        raise SystemExit(f"{sortie}/val.bin existe deja : on ne change jamais le texte de mesure.")
    n_val = max(2 << 20, int(len(octets) * PART_MESURE))
    if len(octets) < n_val * 4:
        raise SystemExit(f"Trop peu de texte ({len(octets) / 1e6:.1f} Mo) : il en faut au moins {n_val * 4 / 1e6:.0f} Mo.")
    (sortie / "val.bin").write_bytes(octets[:n_val])                 # mesure : sert a la selection
    (sortie / "test.bin").write_bytes(octets[n_val:2 * n_val])       # controle : jamais utilise pour choisir
    (sortie / "train.bin").write_bytes(octets[2 * n_val:])
    print(f"mesure : {n_val / 1e6:.1f} Mo   controle cache : {n_val / 1e6:.1f} Mo   "
          f"entrainement : {(len(octets) - 2 * n_val) / 1e6:.1f} Mo   -> {sortie}")


def fineweb(mo):
    from datasets import load_dataset
    ds = load_dataset("HuggingFaceFW/fineweb-edu", name="sample-10BT", split="train", streaming=True)
    morceaux, taille = [], 0
    for doc in ds:
        b = doc["text"].encode("utf-8") + b"\n\n"
        morceaux.append(b)
        taille += len(b)
        if taille >= mo << 20:
            break
    return b"".join(morceaux)


def local(dossier):
    exts = {".txt", ".md", ".py", ".html", ".tex", ".csv", ".json"}
    fichiers = sorted(p for p in Path(dossier).rglob("*") if p.is_file() and p.suffix in exts)
    return b"\n\n".join(p.read_bytes() for p in fichiers)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument("--fineweb", type=int, help="megaoctets de FineWeb-Edu")
    g.add_argument("--local", help="dossier de fichiers texte")
    a.add_argument("--sortie", default="donnees")
    o = a.parse_args()
    ecrire(fineweb(o.fineweb) if o.fineweb else local(o.local), Path(o.sortie))
    # Les fils de telechargement de `datasets` peuvent planter a la fermeture de Python (core dump) alors que
    # les fichiers sont deja ecrits : on quitte tout de suite, proprement.
    import os
    import sys
    sys.stdout.flush()
    os._exit(0)

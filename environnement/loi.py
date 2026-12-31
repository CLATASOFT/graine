"""Loi des nombres premiers : verifie qu'une graine ne contient que des nombres premiers.

- genes.json : toute valeur numerique est un nombre premier.
- fichiers .py : tout litteral numerique est premier, ou 0, ou 1 (0.0 et 1.0 compris).
"""
import ast
import json
from pathlib import Path


def premier(n):
    if not isinstance(n, int) or isinstance(n, bool) or n < 2:
        return False
    i = 2
    while i * i <= n:
        if n % i == 0:
            return False
        i += 1
    return True


def _genes(v, chemin, fautes):
    if isinstance(v, dict):
        for k, x in v.items():
            _genes(x, f"{chemin}.{k}", fautes)
    elif isinstance(v, list):
        for i, x in enumerate(v):
            _genes(x, f"{chemin}[{i}]", fautes)
    elif isinstance(v, bool) or not isinstance(v, (int, float)):
        fautes.append(f"{chemin} = {v!r} n'est pas un nombre")
    elif not premier(v):
        fautes.append(f"{chemin} = {v} n'est pas premier")


def verifier(graine):
    graine = Path(graine)
    fautes = []
    try:
        _genes(json.loads((graine / "genes.json").read_text()), "genes", fautes)
    except Exception as e:
        fautes.append(f"genes.json illisible : {e}")
    for f in sorted(graine.glob("*.py")):
        try:
            arbre = ast.parse(f.read_text())
        except SyntaxError as e:
            fautes.append(f"{f.name} : erreur de syntaxe ({e})")
            continue
        for n in ast.walk(arbre):
            if isinstance(n, ast.Constant) and type(n.value) in (int, float, complex):
                v = n.value
                if v in (0, 1):
                    continue
                if isinstance(v, int) and premier(abs(v)):
                    continue
                fautes.append(f"{f.name} ligne {n.lineno} : {v!r} n'est ni premier, ni 0, ni 1")
    return fautes


if __name__ == "__main__":
    import sys
    r = verifier(sys.argv[1])
    print("\n".join(r) if r else "Loi respectee : que des nombres premiers.")
    sys.exit(1 if r else 0)

"""Le critique : relit chaque graine fille AVANT qu'elle consomme du GPU.

Il est dans l'environnement, pas dans la graine : une lignee ne peut pas affaiblir son propre critique.
Trois filtres, du moins cher au plus cher :
  1. doublon    : la fille est identique a une graine deja essayee (gratuit) ;
  2. syntaxe    : un fichier .py ne compile pas (gratuit) ;
  3. relecture  : optionnelle, par Claude Code (`claude -p`, dans le forfait) ou par l'API (payante).
     Le critique ne refuse que deux choses : un bug qui fera planter ou casser le contrat,
     ou une idee deja essayee sans gain. Dans le doute, il laisse passer : il ne doit pas tuer l'exploration.
"""
import difflib
import hashlib
import json
import os
import py_compile
import subprocess
from pathlib import Path

FICHIERS = ("genes.json", "grow.py", "reproduce.py")


def empreinte(graine):
    h = hashlib.sha256()
    for f in FICHIERS:
        p = Path(graine) / f
        if not p.exists():
            continue
        t = p.read_text()
        if f == "genes.json":
            try:
                t = json.dumps(json.loads(t), sort_keys=True)
            except ValueError:
                pass
        h.update(f.encode() + b"\0" + t.encode() + b"\0")
    return h.hexdigest()[:16]


def difference(parent, fille):
    lignes = []
    for f in FICHIERS + ("genome.md",):
        a = (Path(parent) / f).read_text().splitlines() if (Path(parent) / f).exists() else []
        b = (Path(fille) / f).read_text().splitlines() if (Path(fille) / f).exists() else []
        lignes += difflib.unified_diff(a, b, f"parent/{f}", f"fille/{f}", lineterm="", n=2)
    return "\n".join(lignes)


def _relire(mode, texte, delai):
    if mode == "claude":
        r = subprocess.run(["claude", "-p", "--output-format", "text"], input=texte,
                           capture_output=True, text=True, timeout=delai)
        return r.stdout
    import anthropic
    client = anthropic.Anthropic(timeout=delai)
    rep = client.messages.create(model=os.environ.get("MODELE_CRITIQUE", "claude-sonnet-5-6"), max_tokens=1009,
                                 messages=[{"role": "user", "content": texte}])
    return rep.content[0].text


def critiquer(parent, fille, empreintes_connues, historique="", mode=None, delai=601):
    """Renvoie (accepte, raison, empreinte)."""
    e = empreinte(fille)
    if e in empreintes_connues:
        return False, f"doublon de {empreintes_connues[e]} (deja essayee)", e
    for f in sorted(Path(fille).glob("*.py")):
        try:
            py_compile.compile(str(f), doraise=True)
        except py_compile.PyCompileError as err:
            return False, f"{f.name} ne compile pas : {err.msg[-300:]}", e
    diff = difference(parent, fille)
    if not diff.strip():
        return False, "aucun changement par rapport au parent", e
    if not mode:
        return True, "", e
    texte = f"""Tu es le critique d'une experience d'evolution de modeles de langage. Une graine fille
(programme qui entraine un modele pendant un temps fixe) va consommer du GPU. Avant ca, verifie-la.

Refuse UNIQUEMENT si :
(a) le changement contient un bug qui fera planter l'entrainement, ou casse le contrat de grow.py
    (arguments --donnees --sortie --budget --vocab --arret --reprendre, construire(genes, vocab),
    sortie logits [B,T,V], modele causal, sauvegarde genes/vocab/poids) ;
(b) l'historique montre que cette meme idee a deja ete essayee sans gain.
Sinon accepte, meme si tu doutes que ca marche : l'exploration compte.

Reponds par une seule ligne : "GO" ou "NON: <raison courte>".

Historique (scores de selection, plus bas = meilleur) :
{historique}

Changements de la fille par rapport a son parent :
{diff[-30011:]}
"""
    try:
        verdict = _relire(mode, texte, delai).strip()
    except Exception as err:
        return True, f"critique indisponible ({err.__class__.__name__}), laissee passer", e
    premiere = verdict.splitlines()[0].strip() if verdict else ""
    if premiere.upper().startswith("NON"):
        return False, "refusee par le critique : " + premiere[3:].lstrip(" :")[:300], e
    return True, "", e

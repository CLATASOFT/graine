"""reproduce.py - la reproduction : la graine ecrit une graine fille.

  python reproduce.py --parent DOSSIER [--autre DOSSIER] --sortie DOSSIER
                      --chercheur aleatoire|claude|api|soi|memo --journal FICHIER --hasard N --delai S

Chercheurs :
  aleatoire  mutation pure : des genes sautent vers un nombre premier voisin (gratuit)
  claude     Claude Code en ligne de commande (`claude -p`), compte dans votre abonnement Claude
  api        API Anthropic (cle ANTHROPIC_API_KEY), facturee a l'usage
  soi        le modele de la graine parente ecrit lui-meme sa fille (la releve)
Si la reponse d'un chercheur est inutilisable, la graine retombe sur la mutation pure.
Loi : tout nombre ecrit ici est premier ; 0 et 1 sont la forme du code.
"""
import argparse
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
from pathlib import Path

FICHIERS = ("genes.json", "grow.py", "reproduce.py", "genome.md", "note.md")


def premier(n):
    if not isinstance(n, int) or isinstance(n, bool) or n < 2:
        return False
    i = 2
    while i * i <= n:
        if n % i == 0:
            return False
        i += 1
    return True


def voisin(n, rng, sens=None):
    sauts = rng.choice((1, 2, 3))
    sens = sens or rng.choice((-1, 1))
    for _ in range(sauts):
        n += sens
        while n > 2 and not premier(n):
            n += sens
        if n < 2:
            n = 2
    return n


def genes_valides(genes):
    def ok(v):
        if isinstance(v, list):
            return all(ok(x) for x in v)
        return premier(v)
    return isinstance(genes, dict) and all(ok(v) for v in genes.values())


def muter(genes, rng):
    """L'orchestrateur peut renforcer la mutation (FORCE_MUTATION) quand l'evolution stagne."""
    g = json.loads(json.dumps(genes))
    cles = sorted(g)
    force = max(1, int(os.environ.get("FORCE_MUTATION", "1")))
    for _ in range(max(1, g.get("taux_mutation", 2)) * force):
        k = rng.choice(cles)
        if isinstance(g[k], list):
            i = rng.randrange(len(g[k]))
            g[k][i] = voisin(g[k][i], rng)
        else:
            g[k] = voisin(g[k], rng)
    return g


def diriger(genes, idee, rng):
    """Mutation dirigee par la memoire : « gene:hausse » ou « gene:baisse » -> un saut de premier voisin."""
    g = json.loads(json.dumps(genes))
    m = re.match(r"\s*(\w+):(hausse|baisse)", idee or "")
    if not m or m.group(1) not in g:
        return None
    k, sens = m.group(1), (1 if m.group(2) == "hausse" else -1)
    if isinstance(g[k], list):
        g[k][0] = voisin(g[k][0], rng, sens)          # une fraction [a, b] monte ou baisse par son numerateur
    else:
        g[k] = voisin(g[k], rng, sens)
    return g if g != genes else None


def echantillonner(parent, invite, limite, fin=b"\n"):
    """Le modele parent continue le texte `invite`, octet par octet, jusqu'a `fin` ou `limite` octets."""
    import torch
    ckpt = parent / "modele.pt"
    if not ckpt.exists():
        return ""
    spec = importlib.util.spec_from_file_location("grow_parent", parent / "grow.py")
    grow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(grow)
    etat = torch.load(ckpt, map_location="cpu")
    m = grow.construire(etat["genes"], etat["vocab"])
    m.load_state_dict(etat["poids"])
    m.eval()
    T = etat["genes"]["contexte"]
    idx = list(invite.encode("utf-8", "ignore")[-T:])
    sortie = []
    with torch.no_grad():
        for _ in range(limite):
            p = torch.softmax(m(torch.tensor([idx[-T:]]))[0, -1], dim=-1)
            o = int(torch.multinomial(p, 1))
            if bytes([o]) == fin:
                break
            idx.append(o)
            sortie.append(o)
    return bytes(sortie).decode("utf-8", "ignore")


def croiser(a, b, rng):
    return {k: json.loads(json.dumps(rng.choice((a, b)).get(k, a[k]))) for k in a}


def lire(dossier):
    return {f: (dossier / f).read_text() for f in FICHIERS if (dossier / f).exists()}


def consigne(parent, autre, journal):
    fichiers = lire(parent)
    bloc = "\n".join(f"===FICHIER {n}===\n{t}" for n, t in fichiers.items())
    autre_txt = ""
    if autre:
        autre_txt = "\nUne seconde graine (croisement possible), ses genes :\n" + (autre / "genes.json").read_text()
    return f"""Tu es le chercheur d'une graine qui fait pousser un modele de langage puis se reproduit.
Lis le genome, le code et l'historique des scores, puis ecris UNE graine fille meilleure.

Objectif : baisser les bits par octet (bpb) mesures par le juge sur un texte jamais vu,
pour un temps de croissance fixe. Plus bas = meilleur.

LOI (sinon la fille est rejetee) :
- toute valeur de genes.json est un nombre premier (fractions : [premier, premier]) ;
- tout nombre ecrit dans un fichier .py est premier, ou 0, ou 1 ;
- garde le contrat de grow.py decrit dans genome.md (arguments, construire(), causalite, modele.pt).
Interdit : lire autre chose que les donnees d'entrainement fournies, toucher au juge.

Change une idee a la fois, nette, que tu juges la plus prometteuse vu l'historique.
Reponds UNIQUEMENT avec les fichiers que tu modifies, chacun complet, dans ce format exact,
plus un fichier note.md d'une ou deux lignes qui dit ce que tu as change et pourquoi :
===FICHIER nom===
contenu
===FIN===

Historique (du plus ancien au plus recent) :
{journal}
{autre_txt}
{os.environ.get("CONSIGNE_PLAN", "")}

Graine parente :
{bloc}
"""


def extraire(texte):
    fin = texte.find("===FIN===")
    if fin >= 0:
        texte = texte[:fin]
    parts = re.split(r"^===FICHIER (\S+)===\n", texte, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2) if parts[i] in FICHIERS}


def chercheur_claude(texte, delai):
    r = subprocess.run(["claude", "-p", "--output-format", "text"], input=texte,
                       capture_output=True, text=True, timeout=delai)
    return r.stdout


def chercheur_api(texte, delai):
    import anthropic
    client = anthropic.Anthropic(timeout=delai)
    modele = os.environ.get("MODELE_CHERCHEUR", "claude-opus-5-6")
    with client.messages.stream(model=modele, max_tokens=32003,
                                messages=[{"role": "user", "content": texte}]) as flux:
        return flux.get_final_text()


def chercheur_soi(texte, parent, delai):
    """La releve : le modele de la graine parente ecrit la fille, octet par octet."""
    import time
    import torch
    t0 = time.time()
    ckpt = parent / "modele.pt"
    if not ckpt.exists():
        return ""
    spec = importlib.util.spec_from_file_location("grow_parent", parent / "grow.py")
    grow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(grow)
    etat = torch.load(ckpt, map_location="cpu")
    m = grow.construire(etat["genes"], etat["vocab"])
    m.load_state_dict(etat["poids"])
    m.eval()
    T = etat["genes"]["contexte"]
    idx = list(texte.encode("utf-8", "ignore")[-T:])
    sortie = []
    with torch.no_grad():
        for _ in range(32003):
            x = torch.tensor([idx[-T:]])
            p = torch.softmax(m(x)[0, -1], dim=-1)
            o = int(torch.multinomial(p, 1))
            idx.append(o)
            sortie.append(o)
            if bytes(sortie[-(len(b"===FIN===")):]) == b"===FIN===" or time.time() - t0 > delai / 2:
                break
    return bytes(sortie).decode("utf-8", "ignore")


def reproduire(parent, autre, sortie, chercheur, journal, hasard, delai):
    rng = random.Random(hasard)
    shutil.copytree(parent, sortie, ignore=shutil.ignore_patterns("modele.pt", "*.log", "score.json", "note.md"))
    genes = json.loads((parent / "genes.json").read_text())
    note = f"chercheur {chercheur}"

    nouveaux = {}
    if chercheur == "memo":
        # MeMo : questions courtes au modele parent ; la premiere reponse qui nomme une idee dirige la fille
        for _ in range(7):
            reponse = echantillonner(parent, "Q: idee prometteuse ? R: ", 97).strip()
            dirige = diriger(genes, reponse, rng)
            if dirige:
                (sortie / "genes.json").write_text(json.dumps(dirige, indent=2) + "\n")
                diff = [k for k in dirige if dirige[k] != genes.get(k)]
                note += " (MeMo) - reponse du modele : " + reponse[:61] + " - genes changes : " + ", ".join(
                    f"{k} {genes.get(k)}->{dirige[k]}" for k in diff)
                (sortie / "note.md").write_text(note + "\n")
                return
        note += " - echec MeMo (reponse inutilisable), mutation pure"
    elif chercheur != "aleatoire":
        texte = consigne(parent, autre, journal)
        try:
            if chercheur == "claude":
                brut = chercheur_claude(texte, delai)
            elif chercheur == "api":
                brut = chercheur_api(texte, delai)
            else:
                brut = chercheur_soi(texte, parent, delai)
            nouveaux = extraire(brut)
        except Exception as e:
            note += f" - echec ({e.__class__.__name__}), mutation pure"
        if "genes.json" in nouveaux:
            try:
                if not genes_valides(json.loads(nouveaux["genes.json"])):
                    nouveaux.pop("genes.json")
            except ValueError:
                nouveaux.pop("genes.json")
        if not set(nouveaux) - {"note.md"}:
            nouveaux = {}

    if nouveaux:
        for nom, contenu in nouveaux.items():
            (sortie / nom).write_text(contenu)
    else:
        if chercheur != "aleatoire" and "echec" not in note:
            note += " - reponse inutilisable, mutation pure"
        if autre and rng.random() < 1 / 3:
            genes = croiser(genes, json.loads((autre / "genes.json").read_text()), rng)
            note += " + croisement"
        enfant = muter(genes, rng)
        diff = [k for k in enfant if enfant[k] != genes.get(k)]
        note += " - genes changes : " + ", ".join(f"{k} {genes.get(k)}->{enfant[k]}" for k in diff)
        (sortie / "genes.json").write_text(json.dumps(enfant, indent=2) + "\n")
        (sortie / "note.md").write_text(note + "\n")
    if not (sortie / "note.md").exists():
        (sortie / "note.md").write_text(note + "\n")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--parent", required=True)
    a.add_argument("--autre")
    a.add_argument("--sortie", required=True)
    a.add_argument("--chercheur", default="aleatoire", choices=("aleatoire", "claude", "api", "soi", "memo"))
    a.add_argument("--journal", default="")
    a.add_argument("--hasard", type=int, default=1009)
    a.add_argument("--delai", type=int, default=1801)
    o = a.parse_args()
    journal = Path(o.journal).read_text() if o.journal and Path(o.journal).exists() else "(vide)"
    reproduire(Path(o.parent), Path(o.autre) if o.autre else None, Path(o.sortie),
               o.chercheur, journal, o.hasard, o.delai)

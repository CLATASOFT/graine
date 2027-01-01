# Génome

Cette graine est un programme qui fait pousser un modèle de langage, puis se reproduit.
Le modèle meurt à chaque génération. Seule la graine se transmet.

## But
Faire baisser le score du juge : les bits par octet (bpb) sur un texte que la graine ne voit jamais,
pour un temps de croissance fixé par l'environnement. Plus bas = meilleur.

## Loi des nombres premiers
1. Toute valeur de `genes.json` est un nombre premier (les fractions s'écrivent [premier, premier]).
2. Tout nombre écrit dans un fichier `.py` de la graine est premier. Seuls 0 et 1, le vide et l'unité,
   sont admis en plus : ce ne sont pas des gènes, ce sont la forme du code.
3. Les grandeurs obligées naissent de produits : largeur du modèle = tetes × dim_tete.
4. Une mutation fait sauter un gène vers un nombre premier voisin.
Le juge rejette toute graine qui viole la loi.

## Ce qui peut changer
Tout : genes.json, grow.py (architecture, optimiseur, données, entraînement), reproduce.py
(la manière de se reproduire), ce génome même.

## Ce qui ne change jamais (l'environnement, hors de la graine)
Le juge, le texte de mesure, le temps de croissance, le vocabulaire (octets).

## Contrat de grow.py avec le juge
- `python grow.py --donnees train.bin --sortie modele.pt --budget SECONDES --vocab V`
- avec `--arret A` : pousser comme pour le budget entier, mais s'arreter a A secondes et sauver l'etat
  complet ; avec `--reprendre etat.pt` : finir la croissance la ou elle s'etait arretee.
  Le juge s'en sert pour couper a mi-chemin une fille nettement plus mauvaise que son parent.
- `construire(genes, vocab)` renvoie un module ; `module(idx[B,T])` renvoie des logits [B,T,V].
- Le modèle doit être causal : la prédiction en position t ne lit que les positions ≤ t.
- `modele.pt` = {"genes", "vocab", "poids"}.

## Le germe contient la graine
À chaque pas, `lignes_germe` lignes du lot viennent du texte de la graine elle-même :
le modèle apprend à lire son propre ADN, pour pouvoir un jour l'écrire.

# La graine

Un programme de quelques kilo-octets qui fait pousser un modèle de langage, puis écrit sa graine fille.
Le modèle meurt à chaque génération ; seule la graine se transmet. Le juge, hors de la graine, trie.

```
graine/                 l'ADN — tout peut y muter
  genome.md             le but et les lois
  genes.json            les constantes (toutes premières)
  grow.py               la croissance : entraîne un modèle à partir des gènes
  reproduce.py          la reproduction : écrit une graine fille
environnement/          le monde — aucune graine n'y touche
  prepare.py            le sol : entraînement + texte de mesure + texte de contrôle caché (octets)
  critique.py           relit chaque fille avant le GPU : doublon, syntaxe, relecture par Claude
  juge.py, mesure.py    la sélection : coupe à mi-chemin, mesure en bits par octet (bpb), causalité
  loi.py                la loi des nombres premiers
  evolve.py             l'orchestrateur : population, tournoi, croisement, archive, reprise
  planificateur.py      la re-planification : avant chaque génération, change de stratégie selon les résultats
  tableau.py            la page de suivi archive/tableau.html, lisible sur téléphone
```

## Loi des nombres premiers
Tout gène est premier ; les fractions s'écrivent [premier, premier]. Tout nombre écrit dans le code de la
graine est premier (0 et 1, le vide et l'unité, sont la forme du code). La largeur du modèle naît d'un
produit : têtes × dimension de tête. Une mutation fait sauter un gène vers un premier voisin.
Vérifier : `python environnement/loi.py graine`

## Lancer sur un GPU loué (1× H100 suffit)
```bash
pip install torch numpy datasets
python environnement/prepare.py --fineweb 1009          # ~1 Go de texte, mis de côté une fois pour toutes
python environnement/evolve.py --chercheur aleatoire --generations 1     # d'abord, pour valider
python environnement/evolve.py --chercheurs claude,soi,aleatoire --critique claude --generations 11   # la nuit
```
Avant de démarrer, `evolve.py` affiche le temps de GPU et le coût estimés, et attend votre « o ».
Relancer la même commande reprend là où l'archive s'est arrêtée. Meilleure graine : `archive/meilleure.txt`.
Suivi : `archive/tableau.html` (courbes, arbre généalogique, ce que chaque fille a changé), une page autonome
lisible sur téléphone.

Ordre de grandeur (estimation) : 7 filles × ~8 min ≈ 1 h de GPU par génération, soit ~2,5 $ à 2,5 $/h,
moins en pratique : les filles refusées ne poussent pas, les filles coupées s'arrêtent à mi-chemin.

## Les quatre défenses de l'évolution
- **Contrôle caché** : un second texte, jamais utilisé pour choisir ni montré au chercheur. Si la meilleure
  graine bat la précédente sur la mesure mais perd sur le contrôle, alerte : la lignée s'adapte au texte
  de mesure au lieu de progresser.
- **Coupe à mi-chemin** : chaque fille pousse la moitié du temps, est mesurée, puis coupée si elle est plus
  de 2 % plus mauvaise que son parent au même moment ; sinon elle reprend exactement là où elle s'était arrêtée.
- **Critique avant le GPU** (`--critique claude|api`) : doublons et syntaxe toujours vérifiés (gratuit) ;
  relecture ensuite. Il ne refuse qu'un bug ou une idée déjà essayée sans gain. Il est dans
  l'environnement : une lignée ne peut pas affaiblir son propre critique.
- **Page de suivi** : régénérée après chaque fille, avec le plan en cours.

## La re-planification (orchestrateur agentique)
Avant chaque génération, `planificateur.py` relit l'archive et choisit une stratégie :
| Mode | Quand | Ce qui change |
|---|---|---|
| surajustement | la meilleure progresse sur la mesure mais recule sur le contrôle | moins de pression de sélection ; alerte |
| relève | le modèle a déjà écrit seul une fille meilleure que son parent | il écrit la majorité des filles |
| coupes | plus de la moitié des dernières filles coupées ou rejetées | changements plus petits, sélection plus stricte |
| stagnation | aucun progrès depuis deux générations | mutations ×3, croisements, branches anciennes, coupe tolérante à 10 % |
| progrès | sinon | on garde le cap |
Il change la stratégie, jamais le budget, ne choisit que parmi les chercheurs autorisés (`--chercheurs`),
et n'utilise jamais le score de contrôle pour choisir une graine. Avant la relève, le modèle n'écrit
qu'environ une fille sur cinq : assez pour détecter le jour où il sait se reproduire.

## Équité de la coupe
Le temps de croissance est fixe : une machine plus chargée fait moins de pas. Le juge étalonne donc la
vitesse de la machine avant chaque croissance ; si elle tourne à moins de 90 % de sa vitesse lors de la
croissance du parent, il ne coupe pas. Utilise un GPU dédié : l'étalonnage protège la coupe, pas le score final.

## Les chercheurs (qui écrit la fille)
| `--chercheur` | Qui | Coût |
|---|---|---|
| `aleatoire` | mutation pure vers des premiers voisins, plus croisement | gratuit |
| `claude` | Claude Code (`claude -p`, à installer et connecter sur la machine) | dans votre abonnement Claude |
| `api` | API Anthropic, clé `ANTHROPIC_API_KEY`, modèle `MODELE_CHERCHEUR` | facturé à l'usage |
| `soi` | le modèle de la graine parente écrit sa propre fille | gratuit |

Si la réponse d'un chercheur est inutilisable ou viole la loi, la graine retombe sur la mutation pure :
la lignée ne meurt jamais d'un mauvais chercheur.

## La relève
Le germe contient la graine : à chaque pas, des lignes du lot viennent du texte de la graine elle-même
(`lignes_germe`). Le modèle apprend à lire son ADN. Quand une fille écrite par `soi` est acceptée et
meilleure que son parent, le modèle sait se reproduire : Claude peut passer la main.

## Mémoire : graphe d'idées, leçons, planificateur
- **Graphe d'idées** (`environnement/memoire.py`, toujours actif) : chaque fille est reliée à l'idée essayée
  (ex. `tetes:baisse`) et à son issue (gain, perte, coupée, rejetée, refusée). Les chercheurs lisent tout le graphe.
  Une idée essayée 3 fois sans aucun gain est refusée par le critique avant le GPU.
- **Leçons** (`--meta claude|api`) : un méta-agent relit le graphe toutes les 3 générations et écrit `archive/lecons.md`.
  Règles gratuites à chaque génération.
- **La mémoire dans le modèle (MeMo)** (`--chercheurs memo`) : le graphe d'idées devient de courtes
  questions/réponses (`Q: idee prometteuse ? R: tetes:baisse`) écrites dans chaque fille (`memoire.md`). Le germe de
  la graine étant fait de ses propres fichiers, le modèle apprend la mémoire de sa lignée en apprenant la langue.
  Le chercheur `memo` interroge le modèle parent et sa réponse dirige la mutation, sans LLM extérieur. Réponse
  inutilisable : retour à la mutation aveugle. Un petit modèle répond mal ; c'est fait pour s'améliorer avec la graine.
- **Planificateur** (`--direction claude|api`) : un modèle coûteux fixe 1 à 3 pistes par génération, que les
  chercheurs suivent. Le score de contrôle caché n'entre jamais dans la mémoire.

## Le réseau : des îles qui échangent leurs graines
Relais public : **https://graine.clatasoft.com** (classement mondial). Chaque participant est une île :
```bash
export JUGE_DOCKER_IMAGE=pytorch/pytorch:latest      # obligatoire : les graines des autres sont du code d'inconnus
python environnement/evolve.py --relais https://graine.clatasoft.com --chercheurs claude,soi,aleatoire --generations 11
```
- **Publication** : chaque fille qui bat la graine de référence part au relais (fichiers, scores, type de machine,
  identifiant d'île tiré au hasard ; rien de personnel). C'est annoncé au lancement ; sans `--relais`, rien ne part.
- **Migration** : à chaque génération, l'île importe les meilleures graines des autres (`--migrants`, 2 par défaut)
  et les fait pousser chez elle. Elles entrent dans sa population et peuvent devenir parents.
- **Confirmation** : ce score local est renvoyé au relais. Une graine refaite avec succès par au moins 2 autres îles
  devient « confirmée ». Les gains se comparent par rapport à la même graine de référence, mesurée sur la même machine.
- **Ancre** : une île spéciale avec un texte de mesure que personne d'autre n'a et le jeton secret (`ANCRE_JETON`).
  Ses verdicts sont « officiels ». Lancer l'ancre : `ANCRE_JETON=... python environnement/evolve.py --relais ... --enfants 0 --migrants 7`.
- **Sécurité** : une graine importée ne s'exécute que dans le conteneur sans réseau ; son `reproduce.py` est remplacé
  par celui de l'île qui l'accueille ; et la mesure fait tourner le modèle dans un processus séparé qui ne reçoit que
  les octets d'entrée, jamais la réponse attendue ni le fichier du texte de mesure.
- **Limite connue** : de fausses îles peuvent envoyer de fausses confirmations. Seul le statut « officielle » (l'ancre)
  fait foi ; les confirmations servent de filtre et de signal.
- Code du relais : `relais/` (Worker Cloudflare + base D1).

## Garde-fous
- Le juge est hors de la graine ; le texte de mesure n'est jamais donné à la croissance.
- Il rejette : un modèle qui regarde le futur, une violation de la loi, un délai dépassé.
- Dès que `claude`, `api` ou `soi` réécrivent le code, fais pousser dans un conteneur sans réseau :
  `export JUGE_DOCKER_IMAGE=pytorch/pytorch:latest`.
- Le nombre de générations est celui que tu autorises ; rien ne tourne au-delà.

## Premier essai sur GPU (31/12/2026)
Un A100-SXM4-80GB, FineWeb-Edu (523 Mo d'entraînement, 5,3 Mo de mesure, 5,3 Mo de contrôle caché), 293 s de
croissance par graine, 3 générations de 7 filles, **mutation au hasard seulement** (ni chercheur LLM, ni critique).

| | bits par octet (mesure) | contrôle caché | paramètres |
|---|---|---|---|
| graine d'origine `g000-00` | 2,1540 | 2,2066 | 13,1 M |
| meilleure graine `g003-00` | **1,7726 (−17,7 %)** | **1,8238 (−17,3 %)** | 1,1 M |

Lignée de la gagnante : `g000-00` → `g001-01` (têtes 7→5, contexte 509→491) → `g002-06` (contexte 491→467)
→ `g003-00` (têtes 5→2, lot 61→67). 22 graines : 11 mesurées, 10 coupées à mi-chemin, 1 rejetée (une mutation a
poussé β1 au-dessus de 1, la fille est morte). 1,5 h de GPU, environ 3,3 $ à 2,19 $/h.

Ce que ça montre : la boucle fonctionne sur du vrai matériel, et le contrôle caché baisse avec la mesure, donc la
lignée ne s'adapte pas au texte de mesure. Ce que ça ne montre pas : ces gains sont des réglages pour un budget fixe
de 5 minutes (un modèle plus petit fait plus de pas dans le même temps), trouvés par mutation aveugle. Les essais
intéressants sont les suivants, avec `--chercheurs claude,soi`.

Relancer sur un pod GPU loué (image PyTorch), en une ligne :
```bash
curl -sL https://raw.githubusercontent.com/CLATASOFT/graine/main/lancer.sh | bash
```

## Testé (31/12/2026, en miniature sur processeur)
- Évolution sur 3 générations (budget 31 s) : origine 3,467 bpb (contrôle 3,438) → meilleure fille
  3,140 (contrôle 3,125). Les deux scores baissent ensemble : pas de surajustement.
- Re-planification : après une génération de filles coupées, mode « coupes » (pas plus petits) ;
  la génération suivante a produit le nouveau meilleur score.
- Étalonnage : une fille a poussé pendant que la machine tournait à 52 % de sa vitesse ; elle n'a pas été
  coupée. (Sans étalonnage, un premier essai avait coupé des filles saines pour cette seule raison.)
- Coupe : des filles nettement plus mauvaises que leur parent à mi-chemin arrêtées, GPU économisé.
- Critique : un doublon et un fichier qui ne compile pas refusés, sans GPU.
- Juge : trois tricheries rejetées (attention non causale, gène 12, nombre 0.5 dans le code).
- Chercheur `soi` : charabia à ce stade, donc retour à la mutation, comme prévu.
- Réseau, trois îles sur trois sols différents + un relais local : A publie ; B importe les graines de A, les refait
  pousser chez elle (≈ 4 % de gain aussi sur son sol) et les confirme ; sa meilleure graine descend d'une migrante de A ;
  l'ancre C les vérifie sur son texte secret → statut « officielle » (gains 7,7 %, 4,5 %, 3,8 %).
- Mesure isolée : même score qu'avant au millième près, triche par le futur toujours rejetée.
- Non lancés ici : le chercheur et le critique `claude` / `api` (ils consomment un abonnement Claude).

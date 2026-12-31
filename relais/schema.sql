CREATE TABLE IF NOT EXISTS graines (
  id TEXT PRIMARY KEY,           -- empreinte des fichiers, calculee par le relais
  parent TEXT,                   -- id reseau du parent, si connu
  ile TEXT NOT NULL,             -- identifiant aleatoire de l'ile qui l'a publiee
  ref TEXT NOT NULL,             -- empreinte de la graine de reference (les gains ne se comparent qu'a reference egale)
  fichiers TEXT NOT NULL,        -- genes.json, grow.py, reproduce.py, genome.md
  gain_declare REAL NOT NULL,    -- (bpb reference - bpb graine) / bpb reference, sur la machine de l'ile
  bpb_declare REAL NOT NULL,
  machine TEXT,
  note TEXT,
  cree INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS graines_ref ON graines(ref, gain_declare DESC);
CREATE INDEX IF NOT EXISTS graines_ile ON graines(ile, cree);

CREATE TABLE IF NOT EXISTS confirmations (
  graine TEXT NOT NULL,
  ile TEXT NOT NULL,             -- l'ile qui a refait pousser la graine chez elle
  gain REAL,                     -- gain mesure par cette ile, par rapport a sa propre reference
  ok INTEGER NOT NULL,           -- 1 : elle a pousse et ete mesuree ; 0 : echec chez cette ile
  officielle INTEGER NOT NULL DEFAULT 0,  -- 1 : mesuree par l'ancre, sur un texte que personne d'autre ne voit
  raison TEXT,
  cree INTEGER NOT NULL,
  PRIMARY KEY (graine, ile)
);

CREATE TABLE IF NOT EXISTS rapports (
  ile TEXT NOT NULL,             -- identifiant aleatoire de l'ile
  contenu TEXT NOT NULL,         -- JSON : journal, meilleure graine, fin du suivi
  cree INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS rapports_ile ON rapports(ile, cree);

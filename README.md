# La graine — a seed that grows language models

*Version française : [LISEZMOI.md](LISEZMOI.md)*

A few kilobytes of code that grow a language model, then write their own offspring.
The model dies every generation; only the seed is passed on. A judge, outside the seed, selects.

## First GPU run (31 Dec 2026)
One A100-SXM4-80GB, FineWeb-Edu (523 MB training, 5.3 MB measurement, 5.3 MB hidden control), 293 s of growth
per seed, 3 generations of 7 children, **random mutation only** (no LLM researcher, no critic).

| | bits per byte (measurement) | hidden control | parameters |
|---|---|---|---|
| origin seed `g000-00` | 2.1540 | 2.2066 | 13.1 M |
| best seed `g003-00` | **1.7726 (−17.7 %)** | **1.8238 (−17.3 %)** | 1.1 M |

Lineage of the winner: `g000-00` → `g001-01` (heads 7→5, context 509→491) → `g002-06` (context 491→467)
→ `g003-00` (heads 5→2, batch 61→67). 22 seeds: 11 measured, 10 cut mid-way, 1 rejected (a mutation pushed
β1 above 1 and the child died). 1.5 h of GPU, about $3.3 at $2.19/h.

What it shows: the loop works on real hardware — select, cut, measure on hidden text, reproduce — and the
control score falls with the measurement score, so the lineage is not overfitting. What it does not show:
the gains here are hyperparameters for a fixed 5-minute budget (a smaller model takes more steps in the same
time), found by blind mutation. The interesting runs are the next ones, with `--chercheurs claude,soi`.

Reproduce on a rented GPU pod (PyTorch image), one line:
```bash
curl -sL https://raw.githubusercontent.com/CLATASOFT/graine/main/lancer.sh | bash
```

```
graine/                 the DNA — everything here can mutate
  genome.md             goal and laws
  genes.json            constants (all prime numbers)
  grow.py               growth: trains a model from the genes
  reproduce.py          reproduction: writes a child seed
environnement/          the world — no seed can touch it
  prepare.py            soil: training text + measurement text + hidden control text (bytes)
  critique.py           reviews every child before it uses GPU: duplicates, syntax, optional LLM review
  juge.py, mesure.py    selection: mid-way cut, bits-per-byte score, causality check, isolated model process
  evolve.py             orchestrator: population, tournament, crossover, archive, resume, network
  planificateur.py      re-planning: changes strategy each generation from the results
  tableau.py            phone-friendly dashboard (archive/tableau.html)
  reseau.py             network client (islands, migration, confirmation)
relais/                 the public relay (Cloudflare Worker + D1)
```

## The law of prime numbers
Every gene is a prime; fractions are written [prime, prime]. Every number written in the seed's code is prime
(0 and 1 — the void and the unit — are the shape of the code, not genes). The model's width is a product:
heads × head dimension. A mutation makes a gene jump to a neighbouring prime. The judge rejects any seed
that breaks the law. Check: `python environnement/loi.py graine`

## Run it (one GPU is enough)
```bash
pip install torch numpy datasets
python environnement/prepare.py --fineweb 1009                     # ~1 GB of text; the measurement text is set aside once
python environnement/evolve.py --chercheur aleatoire --generations 1    # validate with free random mutation
python environnement/evolve.py --chercheurs claude,soi,aleatoire --critique claude --generations 11
```
Before starting, `evolve.py` prints the estimated GPU time and cost and waits for your confirmation.
Running the same command again resumes from the archive.

## Who writes the child seed (`--chercheur`)
| | Who | Cost |
|---|---|---|
| `aleatoire` | pure mutation to neighbouring primes, plus crossover | free |
| `claude` | Claude Code CLI (`claude -p`) | your Claude subscription |
| `api` | Anthropic API (`ANTHROPIC_API_KEY`) | pay per use |
| `soi` | the parent's own model writes its child | free |

If a researcher's answer is unusable or breaks the law, the seed falls back to pure mutation.

**The handover.** The germ contains the seed: every training batch includes lines of the seed's own source,
so the model learns to read its DNA. When a child written by `soi` is accepted and beats its parent,
the model can reproduce itself.

## Four defences of the evolution
- **Hidden control text** — never used to select, never shown to the researcher. If the best seed improves on the
  measurement text but gets worse on the control text, the lineage is overfitting, and you are warned.
- **Mid-way cut** — each child grows half its time, is measured, and is cut if more than 5 % worse than its parent at
  the same point (10 % during stagnation). The machine's speed is calibrated first, so a slower machine never causes a cut.
- **Critic before GPU** — duplicates and syntax always checked (free); optional LLM review that only rejects bugs or
  ideas already tried without gain. It lives in the environment: a lineage cannot weaken its own critic.
- **Isolated measurement** — the model runs in a separate process that only receives input bytes, never the expected
  answer nor the measurement file.

## Memory: an idea graph, lessons, and a planner
- **Idea graph** (`environnement/memoire.py`, always on) — every child is linked to the idea it tried
  (e.g. `heads:down`) and its outcome: gain, loss, cut mid-way, rejected, refused. Researchers read the whole graph,
  not just the last children. An idea tried 3 times without a single gain is refused by the critic before any GPU.
- **Lessons** (`--meta claude|api`) — a meta-agent reads the graph every 3 generations and writes `archive/lecons.md`
  (what works, what always fails, what crashes, what has not been tried). Free rule-based lessons every generation.
- **Memory as a model (MeMo)** (`--chercheurs memo`) — the idea graph is turned into short question/answer
  lines (`Q: promising idea ? R: heads:down`) written into each child as `memoire.md`. Because the seed's germ is
  made of its own files, the model learns its lineage's memory while it learns language. The `memo` researcher
  then asks the parent model `Q: promising idea ? R:` and its answer steers the mutation — no external LLM.
  If the answer is unusable the child falls back to blind mutation. Tiny models answer badly; it is built to
  improve as the seed grows.
- **Planner** (`--direction claude|api`) — an expensive model sets 1 to 3 directions per generation; the researchers
  (`--chercheurs`) write the children along them. The hidden control score never enters the memory.

## The network: islands that exchange seeds
Public relay and world ranking: **https://graine.clatasoft.com**
```bash
export JUGE_DOCKER_IMAGE=pytorch/pytorch:latest      # mandatory: other islands' seeds are code written by strangers
python environnement/evolve.py --relais https://graine.clatasoft.com --chercheurs claude,soi,aleatoire --generations 11
```
- **Publish** — each child that beats the reference seed is sent to the relay: its files, scores, machine type and a
  random island id. Nothing personal. Announced at start-up; without `--relais`, nothing is sent.
- **Migrate** — each generation, the island imports the best seeds of other islands and grows them on its own soil.
- **Confirm** — that local score goes back to the relay. A seed re-grown successfully by 2 other islands is "confirmed".
- **Anchor** — a special island with a measurement text nobody else has; its verdicts are "official".
- **Safety** — imported seeds only run inside a container without network; their `reproduce.py` is replaced by the
  host island's trusted one. Known limit: fake islands can send fake confirmations; only "official" counts.

## Status
Research code, tested end to end at miniature scale on CPU (three generations, three islands, relay, anchor),
then on one A100 (above).
It is an engine to search for training recipes, not a ready-made assistant: the models it grows are small
until someone gives it serious compute. Contributions of seeds, ideas and GPUs are welcome.

## License
MIT — see [LICENSE](LICENSE). © 2026 Clatasoft.

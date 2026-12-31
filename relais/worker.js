// Relais de la graine : les iles publient leurs graines, importent celles des autres,
// et confirment les graines des autres en les refaisant pousser chez elles.
// Aucune donnee personnelle : ni nom, ni adresse IP, ni chemin de fichier.
// Une ile = un identifiant aleatoire tire par le programme.

const FICHIERS = ["genes.json", "grow.py", "reproduce.py", "genome.md"];
const MAX_FICHIER = 32 * 1024;
const MAX_CORPS = 160 * 1024;
const MAX_PUBLICATIONS_HEURE = 61;   // par ile
const MIN_CONFIRMATIONS = 2;         // confirmations de pairs pour qu'une graine soit « confirmee »

const json = (o, status = 200) =>
  new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json; charset=utf-8" } });
const erreur = (m, status = 400) => json({ erreur: m }, status);

function premier(n) {
  if (!Number.isInteger(n) || n < 2) return false;
  for (let i = 2; i * i <= n; i++) if (n % i === 0) return false;
  return true;
}
function genesPremiers(v) {
  if (Array.isArray(v)) return v.every(genesPremiers);
  if (v && typeof v === "object") return Object.values(v).every(genesPremiers);
  return premier(v);
}
const ileValide = s => typeof s === "string" && /^[a-f0-9]{16,64}$/.test(s);
const idValide = s => typeof s === "string" && /^[a-f0-9]{16,64}$/.test(s);

async function sha256(texte) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texte));
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, "0")).join("");
}

async function lireCorps(req) {
  const t = await req.text();
  if (t.length > MAX_CORPS) throw new Error("corps trop grand");
  return JSON.parse(t);
}

// Gain d'une graine : officiel (ancre) d'abord, sinon mediane des confirmations, sinon declare.
async function etat(env, ids) {
  if (!ids.length) return {};
  const q = ids.map(() => "?").join(",");
  const { results } = await env.DB.prepare(
    `SELECT graine, ile, gain, ok, officielle FROM confirmations WHERE graine IN (${q})`).bind(...ids).all();
  const par = {};
  for (const r of results) (par[r.graine] ||= []).push(r);
  const out = {};
  for (const id of ids) {
    const c = par[id] || [];
    const off = c.find(r => r.officielle);
    const oks = c.filter(r => !r.officielle && r.ok).map(r => r.gain).sort((a, b) => a - b);
    const refus = c.filter(r => !r.officielle && !r.ok).length;
    out[id] = {
      officiel: off ? { gain: off.gain, ok: !!off.ok } : null,
      confirmations: oks.length, refus,
      gain_confirme: oks.length ? oks[Math.floor((oks.length - 1) / 2)] : null,
    };
  }
  return out;
}

function statut(g, e) {
  if (e.officiel) return e.officiel.ok ? "officielle" : "refusee par l'ancre";
  if (e.confirmations >= MIN_CONFIRMATIONS && e.confirmations > e.refus) return "confirmee";
  if (e.refus > e.confirmations) return "contestee";
  return "declaree";
}
function gainRetenu(g, e) {
  if (e.officiel) return e.officiel.gain;
  if (e.confirmations >= MIN_CONFIRMATIONS) return e.gain_confirme;
  return g.gain_declare;
}
const RANG = { "officielle": 0, "confirmee": 1, "declaree": 2, "contestee": 3, "refusee par l'ancre": 4 };

async function classement(env, ref, n, avecFichiers, exclureIle) {
  const { results } = await env.DB.prepare(
    `SELECT id, parent, ile, ref, gain_declare, bpb_declare, machine, note, cree${avecFichiers ? ", fichiers" : ""}
     FROM graines WHERE ref = ? ORDER BY gain_declare DESC LIMIT 501`).bind(ref).all();
  const e = await etat(env, results.map(r => r.id));
  const liste = results
    .filter(g => !exclureIle || g.ile !== exclureIle)
    .map(g => {
      const s = statut(g, e[g.id]);
      return { id: g.id, parent: g.parent, statut: s, gain: gainRetenu(g, e[g.id]),
               gain_declare: g.gain_declare, bpb_declare: g.bpb_declare, confirmations: e[g.id].confirmations,
               refus: e[g.id].refus, machine: g.machine, note: g.note, cree: g.cree,
               ...(avecFichiers ? { fichiers: JSON.parse(g.fichiers) } : {}) };
    })
    .filter(g => g.statut !== "refusee par l'ancre" && g.statut !== "contestee")
    .sort((a, b) => (RANG[a.statut] - RANG[b.statut]) || (b.gain - a.gain));
  return liste.slice(0, n);
}

async function publier(req, env) {
  const c = await lireCorps(req);
  if (!ileValide(c.ile) || !idValide(c.ref)) return erreur("ile ou ref invalide");
  if (!c.fichiers || typeof c.fichiers !== "object") return erreur("fichiers manquants");
  const fichiers = {};
  for (const f of FICHIERS) {
    if (typeof c.fichiers[f] !== "string") return erreur(`fichier manquant : ${f}`);
    if (c.fichiers[f].length > MAX_FICHIER) return erreur(`fichier trop grand : ${f}`);
    fichiers[f] = c.fichiers[f];
  }
  let genes;
  try { genes = JSON.parse(fichiers["genes.json"]); } catch { return erreur("genes.json illisible"); }
  if (!genesPremiers(genes)) return erreur("loi des nombres premiers violee dans genes.json");
  const gain = Number(c.gain), bpb = Number(c.bpb);
  if (!Number.isFinite(gain) || !Number.isFinite(bpb) || gain < -1 || gain > 1) return erreur("scores invalides");
  const heure = Date.now() - 3600e3;
  const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM graines WHERE ile = ? AND cree > ?")
    .bind(c.ile, heure).first();
  if (n >= MAX_PUBLICATIONS_HEURE) return erreur("trop de publications cette heure-ci", 429);
  const id = (await sha256(JSON.stringify(FICHIERS.map(f => [f, fichiers[f]])))).slice(0, 32);
  const parent = idValide(c.parent) ? c.parent : null;
  const r = await env.DB.prepare(
    `INSERT OR IGNORE INTO graines (id, parent, ile, ref, fichiers, gain_declare, bpb_declare, machine, note, cree)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
    .bind(id, parent, c.ile, c.ref, JSON.stringify(fichiers), gain, bpb,
          String(c.machine || "").slice(0, 61), String(c.note || "").slice(0, 401), Date.now()).run();
  return json({ id, nouvelle: r.meta.changes === 1 });
}

async function confirmer(req, env) {
  const c = await lireCorps(req);
  if (!idValide(c.id) || !ileValide(c.ile)) return erreur("id ou ile invalide");
  const g = await env.DB.prepare("SELECT ile, ref FROM graines WHERE id = ?").bind(c.id).first();
  if (!g) return erreur("graine inconnue", 404);
  const officielle = env.ANCRE_JETON && req.headers.get("x-ancre") === env.ANCRE_JETON ? 1 : 0;
  if (g.ile === c.ile && !officielle) return erreur("une ile ne confirme pas ses propres graines");
  const gain = Number(c.gain);
  if (c.ok && (!Number.isFinite(gain) || gain < -1 || gain > 1)) return erreur("gain invalide");
  await env.DB.prepare(
    `INSERT OR REPLACE INTO confirmations (graine, ile, gain, ok, officielle, raison, cree) VALUES (?, ?, ?, ?, ?, ?, ?)`)
    .bind(c.id, c.ile, c.ok ? gain : null, c.ok ? 1 : 0, officielle, String(c.raison || "").slice(0, 301), Date.now()).run();
  return json({ ok: true, officielle: !!officielle });
}

function page(liste, ref) {
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const lignes = liste.map((g, i) => `<tr><td>${i + 1}</td><td class="${g.statut}">${esc(g.statut)}</td>
    <td>${(g.gain * 100).toFixed(2)} %</td><td>${g.confirmations}</td><td class=d>${esc(g.note).slice(0, 160)}</td></tr>`).join("");
  return `<!DOCTYPE html><html lang=fr><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>La graine — classement mondial</title><style>body{font:12px/1.4 system-ui,sans-serif;margin:10px;max-width:760px;color:#222}
h1{font-size:16px}.d{color:#666}table{border-collapse:collapse;width:100%}td{border-top:1px solid #eee;padding:3px 4px;vertical-align:top}
.officielle{color:#1a7f37;font-weight:600}.confirmee{color:#1a7f37}.declaree{color:#b45309}</style></head><body>
<h1>La graine — classement mondial</h1>
<p class=d>Des graines de quelques kilo-octets font pousser des modèles de langage, puis se reproduisent. Chaque île du réseau fait
évoluer les siennes, importe celles des autres et les refait pousser chez elle pour les confirmer. Gain = progrès en bits par octet
par rapport à la graine d'origine, mesuré sur la même machine. <b>officielle</b> : vérifiée par l'ancre sur un texte que personne
d'autre ne voit · <b>confirmée</b> : refaite chez au moins ${MIN_CONFIRMATIONS} autres îles · <b>déclarée</b> : pas encore vérifiée.</p>
<table><tr class=d><td>#</td><td>statut</td><td>gain</td><td>confirmations</td><td>ce qui a changé</td></tr>${lignes ||
"<tr><td colspan=5 class=d>Aucune graine pour l'instant.</td></tr>"}</table>
<p class=d>Référence : ${esc(ref)}</p></body></html>`;
}

// Rapport de fin d'une ile (journal, meilleure graine) : garde les resultats quand la machine est detruite.
// Lisible seulement par qui connait l'identifiant aleatoire de l'ile.
async function rapport(req, env) {
  const t = await req.text();
  if (t.length > MAX_CORPS) return erreur("rapport trop grand", 413);
  const c = JSON.parse(t);
  if (!ileValide(c.ile)) return erreur("ile invalide");
  const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM rapports WHERE ile = ? AND cree > ?")
    .bind(c.ile, Date.now() - 3600e3).first();
  if (n >= 7) return erreur("trop de rapports cette heure-ci", 429);
  await env.DB.prepare("INSERT INTO rapports (ile, contenu, cree) VALUES (?, ?, ?)").bind(c.ile, t, Date.now()).run();
  return json({ ok: true });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    try {
      if (req.method === "POST" && url.pathname === "/graines") return await publier(req, env);
      if (req.method === "POST" && url.pathname === "/confirmations") return await confirmer(req, env);
      if (req.method === "POST" && url.pathname === "/rapports") return await rapport(req, env);
      if (req.method === "GET" && url.pathname === "/rapports") {
        const ile = url.searchParams.get("ile");
        if (!ileValide(ile)) return erreur("ile invalide");
        const r = await env.DB.prepare("SELECT contenu, cree FROM rapports WHERE ile = ? ORDER BY cree DESC LIMIT 1").bind(ile).first();
        return r ? new Response(r.contenu, { headers: { "content-type": "application/json; charset=utf-8" } }) : erreur("aucun rapport", 404);
      }
      if (req.method === "GET" && url.pathname === "/meilleures") {
        const ref = url.searchParams.get("ref");
        if (!idValide(ref)) return erreur("ref invalide");
        const n = Math.min(31, Math.max(1, Number(url.searchParams.get("n")) || 7));
        const ile = url.searchParams.get("exclure_ile");
        return json(await classement(env, ref, n, true, ileValide(ile) ? ile : null));
      }
      if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/classement")) {
        let ref = url.searchParams.get("ref");
        if (!idValide(ref)) {
          const r = await env.DB.prepare("SELECT ref, COUNT(*) AS n FROM graines GROUP BY ref ORDER BY n DESC LIMIT 1").first();
          ref = r ? r.ref : null;
        }
        const liste = ref ? await classement(env, ref, 101, false, null) : [];
        if (url.pathname === "/classement") return json({ ref, graines: liste });
        return new Response(page(liste, ref), { headers: { "content-type": "text/html; charset=utf-8" } });
      }
      return erreur("introuvable", 404);
    } catch (e) {
      return erreur("requete invalide : " + (e.message || e), 400);
    }
  },
};

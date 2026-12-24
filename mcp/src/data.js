// Reads the small files that tracker/ai.py publishes with the website.
const KEEP = 10 * 60 * 1000, MOST = 40;
const held = new Map();

/** A published file as an object, or null if there is no such file. */
export async function load(env, name) {
  const old = held.get(name);
  if (old && Date.now() - old.at < KEEP) return old.data;
  const r = await fetch(env.DATA + name, {cf: {cacheTtl: 600, cacheEverything: true}});
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`The tracker's website answered ${r.status}`);
  const data = await r.json();
  held.delete(name);
  held.set(name, {at: Date.now(), data});
  if (held.size > MOST) held.delete(held.keys().next().value);
  return data;
}

const CRC = Uint32Array.from({length: 256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? n >>> 1 ^ 0xEDB88320 : n >>> 1; return n; });
export function crc(s) {
  let c = -1;
  for (const b of new TextEncoder().encode(s)) c = CRC[(c ^ b) & 255] ^ c >>> 8;
  return (c ^ -1) >>> 0;
}

export async function record(env, folder, key) {
  const {files} = await index(env);
  return (await load(env, `${folder}/${crc(key) % files}.json`))?.[key] ?? null;
}

export async function index(env) {
  const i = await load(env, "index.json");
  if (!i) throw new Error("The tracker hasn't published its files for AI assistants yet");
  return i;
}

// the same splitting as words() in tracker/ai.py
export const words = s => String(s ?? "").normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().replaceAll("'", "").match(/[a-z0-9]+/g) ?? [];

/** People, firms and stocks whose name matches, best first: [{id, name, kind, about}]. */
export async function search(env, query, {stocks = true, people = true, limit = 10} = {}) {
  const {common, pairs} = await index(env), all = words(query);
  let want = all.filter(w => w.length > 1 && !common.includes(w));
  if (!want.length) want = all.filter(w => w.length > 1);        // "Trust Co" has nothing but common words
  const files = [...new Set([...want].sort((a, b) => b.length - a.length).slice(0, 3).map(w => w.slice(0, 2)))].filter(p => pairs.includes(p));
  if (all.length === 1 && all[0].length === 1 && pairs.includes(all[0] + "_")) { files.push(all[0] + "_"); want = all; }
  const seen = new Map();
  for (const list of await Promise.all(files.map(f => load(env, `names/${f}.json`))))
    for (const e of list ?? []) {
      if (seen.has(e[0]) || !(e[2] === "Stock" ? stocks : people)) continue;
      const mine = words(`${e[1]} ${e[3]} ${e[2] === "Stock" ? e[0] : ""}`);
      let hit = 0, exact = 0;
      for (const w of want) if (mine.includes(w)) { hit++; exact++; } else if (mine.some(m => m.startsWith(w))) hit++;
      if (hit) seen.set(e[0], {e, s: hit * 100 + exact * 10 + e[4] + (e[2] === "Stock" && e[0].toLowerCase() === query.trim().toLowerCase() ? 50 : 0), hit});
    }
  const found = [...seen.values()].sort((a, b) => b.s - a.s), most = found[0]?.hit;
  return found.filter(x => x.hit === most).slice(0, limit).map(({e, s}) => ({id: e[0], name: e[1], kind: e[2], about: e[3] || undefined, score: s}));
}

/** Rows of a {columns, rows} table that pass, with how many there were. */
export function cut(t, keep, limit, by, up = false) {
  const at = Object.fromEntries(t.columns.map((c, i) => [c, i]));
  let rows = keep ? t.rows.filter(r => keep(c => r[at[c]])) : t.rows;
  if (by) {
    const i = at[by], s = up ? 1 : -1;
    if (i === undefined) throw new Error(`There is no column "${by}". Columns: ${t.columns.join(", ")}`);
    rows = [...rows].sort((a, b) => a[i] == null ? 1 : b[i] == null ? -1 : (typeof a[i] === "string" ? a[i].localeCompare(b[i]) : a[i] - b[i]) * s);
  }
  return {matching: rows.length, shown: Math.min(limit, rows.length), columns: t.columns, rows: rows.slice(0, limit)};
}

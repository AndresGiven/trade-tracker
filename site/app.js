"use strict";
{
const $ = s => document.querySelector(s), main = $("#main");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
const nf = (n, d = 0) => n == null ? "" : n.toLocaleString("en-US", {maximumFractionDigits: d, minimumFractionDigits: d});
let exact = false;                                            // full numbers while a table is being copied
const money = n => n == null ? "" : exact ? String(Math.round(n)) : (n < 0 ? "−" : "") + "$" + (a => a >= 1e12 ? nf(a / 1e12, 2) + "T" : a >= 1e9 ? nf(a / 1e9, 1) + "B" : a >= 1e6 ? nf(a / 1e6, 1) + "M" : a >= 1e3 ? nf(a / 1e3) + "K" : nf(a))(Math.abs(n));
const signed = (n, d = 1, u = "") => n == null ? "" : `<span class="${n > 0 ? "buy" : n < 0 ? "sell" : ""}">${n > 0 ? "+" : n < 0 ? "−" : ""}${nf(Math.abs(n), d)}${u}</span>`;
const day = s => s ? new Date(s + "T12:00").toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"}) : "";
const ago = n => { const d = new Date(); d.setDate(d.getDate() - n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, 0)}-${String(d.getDate()).padStart(2, 0)}`; };
const range = (a, b) => a == null ? "" : b && b !== a ? `${money(a)} to ${money(b)}` : money(a);
const link = u => /^https:\/\//.test(u || "") ? `<a href="${esc(u)}" target="_blank" rel="noopener">Filing</a>` : "";
const KIND = {congress: "Congress", executive: "Administration", fund: "Fund manager", insider: "Company insider", activist: "5%+ owner"};
const ACT = {new: "New", add: "Added", cut: "Reduced", exit: "Sold out", held: "Unchanged"};
const person = (id, n) => `<a href="#p-${esc(id)}">${esc(n)}</a>`, stock = t => t ? `<a class="t" href="#t-${esc(t)}">${esc(t)}</a>` : "";
const word = s => ({buy: '<span class="buy">Bought</span>', sell: '<span class="sell">Sold</span>', exchange: "Exchanged", report: "Quarterly report", scan: "Scanned report"})[s] || esc(s);

const store = {get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} }};
let watch = new Set(store.get("watch", []));
const star = id => `<button data-watch="${esc(id)}" aria-pressed="${watch.has(id)}">${watch.has(id) ? "Following" : "Follow"}</button>`;

const cache = {};
let mode = "default";
const kept = (k, get) => cache[k] ??= get().catch(e => { delete cache[k]; throw e; });      // a failed download is tried again next time
const load = (f, how = "json") => kept(f, () => fetch("data/" + f, {cache: mode}).then(r => { if (!r.ok) throw Error(f); return r[how](); }));
const rows = f => kept("rows:" + f, () => load(f).then(d => d.rows.map(r => Object.fromEntries(d.cols.map((c, i) => [c, r[i]])))));
const crc = s => { let c = -1; for (const b of new TextEncoder().encode(s)) { c ^= b; for (let k = 0; k < 8; k++) c = c >>> 1 ^ (c & 1 ? 0xEDB88320 : 0); } return (c ^ -1) >>> 0; };
const shard = async (dir, k, again) => {
  const {shards, built} = await load("meta.json"), got = (await load(`${dir}/${crc(k) % shards}.json`))[k];
  if (got || again) return got;
  const now = await fetch("data/meta.json", {cache: "no-cache"}).then(r => r.json()).catch(() => null);      // the site may have been rebuilt while this page was open
  if (!now || now.built === built) return;
  for (const f in cache) delete cache[f];
  mode = "no-cache";
  return shard(dir, k, true);
};
/* What a page needs to begin. If the visitor has gone to another page in the meantime, this one stops here. */
const need = async list => { const me = turn, got = await Promise.all(list); if (me !== turn) throw Error("left the page"); return got; };
/* Does the text contain every typed word, whatever the order, accents or dots? */
const fold = s => String(s ?? "").normalize("NFKD").replace(/[\u0300-\u036f'’]/g, "").toLowerCase().replace(/[.,-]/g, " ");
const typed = q => { const w = fold(q).split(/\s+/).filter(Boolean); return s => !w.length || (s = fold(s), w.every(x => s.includes(x))); };

/* A sortable table that shows 100 rows at a time. Columns: [heading, cell html, sort value or null, right-aligned?] */
let made = 0;
const tables = {};
function table(list, cols, {sort = -1, up = false, step = 100, empty = "Nothing here yet.", csv} = {}) {
  const id = "tb" + ++made;
  tables[id] = {list, cols, sort, up, show: step, step, csv};
  return `<div id="${id}">${list.length ? draw(id) : `<p class="mute">${empty}</p>`}</div>`;
}
function ordered(t) {
  const f = t.cols[t.sort]?.[2];
  if (!f) return t.list;
  const s = t.up ? 1 : -1;
  return [...t.list].sort((a, b) => { const x = f(a), y = f(b); return x == null ? 1 : y == null ? -1 : (typeof x === "string" ? x.localeCompare(y) : x - y) * s; });
}
function draw(id) {
  const t = tables[id], l = ordered(t);
  const by = t.cols.map((c, i) => c[2] ? `<option value="${i}"${t.sort === i ? " selected" : ""}>${c[0] || "Other"}</option>` : "").join("");
  return (by && t.list.length > 3 ? `<div class="bar sortby"><label>Sort by <select data-by="${id}">${t.sort < 0 ? '<option value="-1">As listed</option>' : ""}${by}</select></label>${t.sort < 0 ? "" : `<button data-sort="${id},${t.sort}" aria-label="Reverse the order">${t.up ? "↑" : "↓"}</button>`}</div>` : "") + `<div class="panel"><table class="stack"><thead><tr>${t.cols.map((c, i) => `<th class="${c[3] ? "r" : ""}" ${t.sort === i ? `aria-sort="${t.up ? "ascending" : "descending"}"` : ""}>${c[2] ? `<button data-sort="${id},${i}">${c[0]}${t.sort === i ? (t.up ? " ↑" : " ↓") : ""}</button>` : c[0]}</th>`).join("")}</tr></thead>
  <tbody>${l.slice(0, t.show).map(r => `<tr>${t.cols.map((c, i) => `<td class="${c[3] ? "r" : ""}${i ? "" : " lead"}" data-l="${c[0]}">${c[1](r) ?? ""}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
  <div class="bar more">${l.length > t.show ? `<button data-more="${id}">Show more</button>` : ""}<small>${nf(Math.min(t.show, l.length))} of ${nf(l.length)}</small>${t.csv ? `<button data-csv="${id}">Copy as CSV</button>` : ""}</div>`;
}
const plain = h => {
  const d = document.createElement("template");
  d.innerHTML = String(h ?? "").replace(/<a href="(https:[^"]*)"[^>]*>(Filing|Post|Archive)<\/a>/g, "$1").replace(/<small|<br>/g, "; $&");
  return d.content.textContent.replace(/\s+/g, " ").replace(/^[;\s]+|[;\s]+$/g, "").replace(/\s*;[;\s]*/g, "; ");
};

function chart(series, dates, names) {
  const slim = innerWidth <= 640, W = slim ? 420 : 900, H = slim ? 250 : 300, L = 8, R = 96, T = 16, B = 28, all = series.flat().filter(v => v != null);
  if (all.length < 4) return "";
  const lo = Math.min(...all), hi = Math.max(...all), x = i => L + i * (W - L - R) / (dates.length - 1), y = v => T + (hi - v) / (hi - lo || 1) * (H - T - B);
  const ends = series.map(s => y(s.at(-1)));
  if (ends.length === 2 && Math.abs(ends[0] - ends[1]) < 18) { const up = ends[0] <= ends[1] ? 0 : 1, m = (ends[0] + ends[1]) / 2; ends[up] = m - 9; ends[1 - up] = m + 9; }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(names.join(" and "))}">${series.map((s, k) => `<path fill="none" stroke="var(${k ? "--mute" : "--hot"})" stroke-width="${k ? 2 : 3}" stroke-linejoin="round" d="${s.map((v, i) => v == null ? "" : (i && s[i - 1] != null ? "L" : "M") + x(i).toFixed(1) + " " + y(v).toFixed(1)).join("")}"/><text x="${W - R + 6}" y="${ends[k] + 5}" style="fill:var(${k ? "--mute" : "--hot"})">${esc(names[k])}</text>`).join("")}
  ${[0, .5, 1].map(f => { const i = Math.round(f * (dates.length - 1)); return `<text x="${x(i)}" y="${H - 8}" text-anchor="${f ? f < 1 ? "middle" : "end" : "start"}">${day(dates[i])}</text>`; }).join("")}</svg>`;
}

/* ---- pages ---- */
const pages = {};
const S = {kind: "", side: "", q: "", mine: false, pk: "congress", pq: "", preset: "agree"};      // filters, kept while the page is open

const feedCols = () => [
  ["Who", r => `<b>${person(r[2], r[3])}</b><small>${esc(r[11])}</small>`, r => r[3]],
  ["What", r => r[4] === "activist" ? `Reported a stake (${esc(r[7])})` : word(r[7]), r => r[7]],
  ["Stock", r => `${stock(r[5])}<small>${esc(r[6])}</small>`, r => r[5]],
  ["Amount", r => r[4] === "activist" ? r[8] == null ? "" : nf(r[8], 1) + "%" : range(r[8], r[9]), r => r[4] === "activist" ? null : r[8], 1],
  ["Traded", r => r[4] === "fund" ? "" : day(r[1]), r => r[1], 1], ["Made public", r => day(r[0]), r => r[0], 1], ["Source", r => link(r[10])]];

pages.latest = async () => {
  const [feed, meta] = await need([load("feed.json"), load("meta.json")]);
  const has = k => feed.some(r => r[4] === k);
  main.innerHTML = `<h1>Latest disclosed trades</h1><p class="mute">Updated ${new Date(meta.built).toLocaleString("en-US", {dateStyle: "medium", timeStyle: "short"})}. ${nf(Object.values(meta.counts).reduce((a, b) => a + b, 0))} people and firms, ${nf(meta.stocks)} stocks.</p>
  <div class="bar" id="kinds">${["", ...Object.keys(KIND).filter(has)].map(k => `<button data-k="${k}" aria-pressed="${S.kind === k}">${k ? KIND[k] : "Everyone"}</button>`).join("")}</div>
  <div class="bar"><label>Show <select id="side"><option value="">all trades</option><option value="buy">purchases</option><option value="sell">sales</option></select></label><label><input type="checkbox" id="mine" style="min-height:24px;width:22px"> Only who I follow</label><input type="search" id="q" placeholder="Filter by name or stock" aria-label="Filter by name or stock"></div><div id="list"></div>`;
  $("#side").value = S.side; $("#mine").checked = S.mine; $("#q").value = S.q;
  const show = () => {
    const q = typed(S.q);
    $("#list").innerHTML = table(feed.filter(r => (!S.kind || r[4] === S.kind) && (!S.side || r[7] === S.side) && (!S.mine || watch.has(r[2]) || watch.has("t:" + r[5])) && q(r[3] + " " + (r[5] || "") + " " + r[6])), feedCols(), {csv: 1, empty: S.mine && !watch.size ? "You aren't following anyone yet. Open a person or stock and press Follow." : "No trades match."});
  };
  $("#kinds").onclick = e => { const b = e.target.closest("[data-k]"); if (!b) return; S.kind = b.dataset.k; for (const x of $("#kinds").children) x.setAttribute("aria-pressed", x === b); show(); };
  $("#side").onchange = e => { S.side = e.target.value; show(); }; $("#mine").onchange = e => { S.mine = e.target.checked; show(); }; $("#q").oninput = e => { S.q = e.target.value; show(); };
  show();
};

const who = r => `<b>${person(r.id, r.n)}</b><small>${esc(r.sub)}</small>`;
const PCOLS = {
  congress: [["Member", who, r => r.n], ["Trades, 1 year", r => nf(r.cnt), r => r.cnt, 1], ["Amount traded, 1 year", r => money(r.vol), r => r.vol, 1], ["Copy vs S&amp;P, 1 year", r => signed(r.gap1), r => r.gap1, 1], ["3 years", r => signed(r.gap3), r => r.gap3, 1], ["5 years", r => signed(r.gap5), r => r.gap5, 1], ["Late filings, 1 year", r => nf(r.late), r => r.late, 1], ["Last filed", r => day(r.last), r => r.last, 1]],
  executive: [["Official", who, r => r.n], ["Trades, 1 year", r => nf(r.cnt), r => r.cnt, 1], ["Amount traded, 1 year", r => money(r.vol), r => r.vol, 1], ["Copy vs S&amp;P, 1 year", r => signed(r.gap1), r => r.gap1, 1], ["Late filings, 1 year", r => nf(r.late), r => r.late, 1], ["Last filed", r => day(r.last), r => r.last, 1]],
  fund: [["Manager", who, r => r.n], ["Portfolio", r => money(r.val), r => r.val, 1], ["Holdings", r => nf(r.cnt), r => r.cnt, 1], ["Top 5 share", r => r.top5 == null ? "" : nf(r.top5) + "%", r => r.top5, 1], ["New", r => nf(r.new), r => r.new, 1], ["Sold out", r => nf(r.out), r => r.out, 1], ["Turnover", r => r.turn == null ? "" : nf(r.turn) + "%", r => r.turn, 1], ["Since filing vs S&amp;P", r => signed(r.since), r => r.since, 1], ["Tested yearly edge", r => r.gapL == null ? "" : signed(r.gapL) + `<small>${nf(r.yrs, 1)} years</small>`, r => r.gapL, 1], ["Last filed", r => day(r.last), r => r.last, 1]],
  insider: [["Insider", who, r => r.n], ["Stock", r => stock(r.t), r => r.t], ["Bought, 1 year", r => money(r.vol), r => r.vol, 1], ["Sold, 1 year", r => money(r.sold), r => r.sold, 1], ["Their buys vs S&amp;P", r => signed(r.avg1), r => r.avg1, 1], ["Last filed", r => day(r.last), r => r.last, 1]],
  activist: [["Owner", who, r => r.n], ["Reports", r => nf(r.cnt), r => r.cnt, 1], ["Activist reports (13D)", r => nf(r.act13d), r => r.act13d, 1], ["Last filed", r => day(r.last), r => r.last, 1]]};
const NOTE = {
  congress: "“Copy vs S&P” is in percentage points a year: what you'd have made buying each disclosed purchase the day after it was filed and selling when they disclosed a sale, compared with the S&P 500. It counts purchases filed in the past five years and is blank for members with fewer than ten.",
  executive: "The President and senior officials, from their reports to the Office of Government Ethics. The reports don't say who made each decision, and the President's run to thousands of trades, so read them as what the accounts did rather than personal picks.",
  fund: "“Tested yearly edge” is the long-run result of copying each filing, in points a year against the S&P 500, tested through December 22, 2026. “Since filing” is how the current portfolio has done since it became public.",
  insider: "Officers, directors and 10% owners buying or selling their own company's stock on the open market.", activist: "Anyone who reported owning more than 5% of a company. A 13D means they may push for changes; a 13G means they say they won't."};

pages.people = async () => {
  const [{counts}] = await need([load("meta.json")]), kinds = Object.keys(KIND).filter(k => counts[k]);
  let all = [], asked;
  main.innerHTML = `<h1>People and firms</h1><div class="bar" id="kinds">${kinds.map(k => `<button data-k="${k}">${{congress: "Congress", executive: "Trump and administration", fund: "Fund managers", insider: "Company insiders", activist: "5%+ owners"}[k]} <small style="color:inherit">${nf(counts[k])}</small></button>`).join("")}</div>
  <div class="bar" id="opts"></div><p class="mute" id="note"></p><div id="list"></div>`;
  const show = () => {
    const k = S.pk, q = typed(S.pq), f = $("#pf")?.value || "";
    let l = all.filter(r => q(r.n + " " + r.sub + " " + (r.t || "") + " " + (r.com || []).join(" ")));
    if (k === "congress") l = l.filter(r => (f === "all" || r.on) && (!["D", "R", "House", "Senate"].includes(f) || r.party === f || r.chamber === f));
    if (k === "executive") l = l.filter(r => f || r.on);
    if (k === "fund") l = l.filter(r => !f ? r.star : f === "picks" ? r.pc || r.pg : f === "long" ? r.tr : 1);
    if (k === "insider") l = l.filter(r => f ? 1 : r.vol > 0);
    $("#list").innerHTML = table(l, PCOLS[k], {sort: {congress: 1, executive: 2, fund: f === "all" ? 1 : 8, insider: 2, activist: 2}[k], csv: 1, empty: "Nobody matches."});
  };
  const pick = async k => {
    S.pk = asked = k; all = [];
    for (const b of $("#kinds").children) b.setAttribute("aria-pressed", b.dataset.k === k);
    const o = {congress: [["", "Serving now"], ["all", "Including former members"], ["D", "Democrats"], ["R", "Republicans"], ["House", "House"], ["Senate", "Senate"]], executive: [["", "Serving now"], ["all", "Including former officials"]], fund: [["", "Well-known managers"], ["picks", "Our top 10 lists"], ["long", "Long track records"], ["all", "All managers"]], insider: [["", "Bought in the past year"], ["all", "Everyone who traded"]], activist: []}[k];
    $("#opts").innerHTML = (o.length ? `<label>Show <select id="pf">${o.map(x => `<option value="${x[0]}">${x[1]}</option>`).join("")}</select></label>` : "") + `<input type="search" id="pq" aria-label="Filter" placeholder="${k === "congress" ? "Name, state or committee" : k === "executive" ? "Name or agency" : "Name or company"}" value="${esc(S.pq)}">`;
    $("#note").textContent = NOTE[k];
    $("#list").innerHTML = `<p class="mute">Loading…</p>`;
    if ($("#pf")) $("#pf").onchange = () => all.length && show();
    $("#pq").oninput = e => { S.pq = e.target.value; if (all.length) show(); };
    const [got] = await need([rows(`people-${k}.json`)]);
    if (asked === k) { all = got; show(); }
  };
  $("#kinds").onclick = e => { const b = e.target.closest("[data-k]"); if (b) { S.pq = ""; pick(b.dataset.k).catch(e => { if (e.message !== "left the page" && $("#list")) $("#list").innerHTML = `<p>The list didn't arrive. Press the button again to retry.</p>`; }); } };
  await pick(kinds.includes(S.pk) ? S.pk : kinds[0]);
};

const ODD = "<small>The numbers in the filing don't fit the stock's price</small>";
const fact = (b, t) => b === "" || b == null ? "" : `<div><b>${b}</b><small>${t}</small></div>`;
pages.p = async id => {
  const [d] = await need([shard("people", id)]), r = d && (d.r ?? (await need([rows("people.json")]))[0].find(x => x.id === id));
  if (!r || !d) return missing();
  let h = `<div class="top"><div><small>${KIND[r.k]}</small><h1>${esc(r.n)}</h1><p class="mute">${esc(r.sub)}</p></div>${star(id)}</div>`;
  if (r.k === "congress" || r.k === "executive") {
    const sc = d.score || {};
    h += `<div class="facts">${fact(nf(r.cnt), "trades disclosed in a year")}${fact(money(r.vol), "traded in a year, estimated")}${[1, 3, 5].map(y => sc[y] ? fact(signed(sc[y][0] - sc[y][1]), `points a year vs S&amp;P, ${y} year${y > 1 ? "s" : ""}`) : "").join("")}${r.n1 >= 5 ? fact(nf(r.win1) + "%", `of ${nf(r.n1)} recent buys are ahead of the S&amp;P`) : ""}${fact(nf(r.late), r.k === "executive" ? "trades flagged as filed late in a year" : "trades filed late in a year")}${r.rn ? fact(signed(r.rec), `track record: points vs S&amp;P six months after ${nf(r.rn)} purchases`) : ""}</div>`;
    if (r.k === "executive") h += `<p class="mute" style="margin-top:20px">${NOTE.executive}</p>`;
    if (r.id === "e-trump-donald-j") h += `<p><a href="#posts">His Truth Social posts, and the companies he names in them</a></p>`;
    if (r.com?.length) h += `<p><b>Committees:</b> ${r.com.map(esc).join(", ")}</p>`;
    if (d.scans?.length) h += `<p class="note">${d.scans.length} new scanned report${d.scans.length > 1 ? "s" : ""} not readable yet: ${d.scans.map(link).join(", ")}</p>`;
    if (d.wrong) h += `<p class="note">${d.wrong} trade${d.wrong > 1 ? "s" : ""} from the past year ${d.wrong > 1 ? "are" : "is"} left out, because the filing gives an impossible date.</p>`;
    if (d.curve) h += `<h2>Growth of $100 copying their purchases</h2><p class="mute">Bought the day after each filing, sold when they disclose a sale. Before costs and taxes.</p>${chart([d.curve.a, d.curve.b], d.curve.d, ["Copying", "S&P 500"])}`;
    const by = {};
    if (d.top?.length) for (const [t, a, b, s, l] of d.top) by[t] = {t, a, b, s, l};
    else for (const t of d.trades) if (t[2] && t[0] >= ago(730)) { const b = by[t[2]] ??= {t: t[2], a: t[3], b: 0, s: 0, l: t[0]}; const v = ((t[5] || 0) + (t[6] || t[5] || 0)) / 2; t[4] === "buy" ? b.b += v : t[4] === "sell" ? b.s += v : 0; }
    h += `<h2>Most traded stocks, past two years</h2>${table(Object.values(by), [["Stock", x => stock(x.t) + `<small>${esc(x.a)}</small>`, x => x.t], ["Bought", x => money(x.b), x => x.b, 1], ["Sold", x => money(x.s), x => x.s, 1], ["Net", x => money(x.b - x.s), x => x.b - x.s, 1], ["Last filed", x => day(x.l), x => x.l, 1]], {sort: 1, step: 10})}`;
    h += `<h2>Every disclosed trade</h2>${d.total > d.trades.length ? `<p class="mute">Showing the latest ${nf(d.trades.length)} of ${nf(d.total)}.</p>` : ""}` + table(d.trades, [["Stock", t => stock(t[2]) + `<small>${esc(t[3])}</small>`, t => t[2]], ["What", t => word(t[4]), t => t[4]], ["Amount", t => range(t[5], t[6]), t => t[5], 1], ["Owner", t => esc((t[7] || "").replace("not_indicated", "").replace("self", "Self").replace(/^./, c => c.toUpperCase()))], ["Traded", t => day(t[1]), t => t[1], 1], ["Made public", t => day(t[0]), t => t[0], 1], ["Source", t => link(t[8])]], {csv: 1, step: 50});
  } else if (r.k === "fund") {
    h += `<div class="facts">${fact(money(r.val), "in reported US stocks")}${fact(nf(r.cnt), "holdings")}${fact(r.top5 == null ? "" : nf(r.top5) + "%", "in the top five")}${fact(r.since == null ? "" : signed(r.since), "points vs S&amp;P since this filing")}${fact(r.gapL == null ? "" : signed(r.gapL), `points a year vs S&amp;P, tested over ${nf(r.yrs, 1)} years`)}${fact(r.pc ? "No. " + r.pc : "", "on Claude's list")}${fact(r.pg ? "No. " + r.pg : "", "on ChatGPT's list")}${r.rn ? fact(signed(r.rec), `track record: points vs S&amp;P six months after ${nf(r.rn)} large purchases`) : ""}</div>
    <p class="mute">Holdings on ${day(r.q)}, filed ${day(r.last)}. ${link(d.url)}. Short positions, cash and most foreign stocks aren't reported.${r.bad ? " Some values in this filing look wrong at the source." : ""}</p>
    <div class="bar"><label>Copy this portfolio with $ <input id="cash" inputmode="numeric" value="10000" style="width:130px"></label><button id="clone" class="go">Show what to buy</button></div><div id="cloned"></div>`;
    const cols = [["Stock", t => (stock(t[0]) || esc(t[1])) + (t[0] ? `<small>${esc(t[1])}</small>` : ""), t => t[0] || t[1]], ["Change", t => `<span class="${/new|add/.test(t[6]) ? "buy" : /cut|exit/.test(t[6]) ? "sell" : ""}">${ACT[t[6]]}</span>${t[7] == null || t[6] === "held" || t[6] === "exit" ? "" : ` ${signed(t[7], 0, "%")}`}`, t => t[7] ?? (t[6] === "new" ? 1e9 : null)], ["Share of portfolio", t => nf(t[4], 1) + "%", t => t[4], 1], ["Was", t => nf(t[5], 1) + "%", t => t[5], 1], ["Value", t => money(t[3]), t => t[3], 1], ["Bought or sold", t => money(t[8]), t => t[8], 1], ["Shares", t => nf(t[2]), t => t[2], 1]];
    h += `<div class="two"><div><h2>Biggest buys last quarter</h2>${table(d.trades.filter(t => /new|add/.test(t[6])).sort((a, b) => b[8] - a[8]).slice(0, 10), [cols[0], cols[1], cols[5]], {step: 10})}</div><div><h2>Biggest sales last quarter</h2>${table(d.trades.filter(t => /cut|exit/.test(t[6])).sort((a, b) => a[8] - b[8]).slice(0, 10), [cols[0], cols[1], cols[5]], {step: 10})}</div></div>
    <h2>Holdings</h2>${r.tr ? "" : `<p class="mute">The largest 25 are shown for managers outside the well-known and long-record lists.</p>`}${table(d.trades.filter(t => t[3] > 0), cols, {sort: 2, csv: 1, step: 50})}`;
    if (d.opts.length) h += `<h2>Options</h2><p class="mute">Value of the shares the options cover, not what was paid.</p>${table(d.opts, [["Stock", t => stock(t[0]) + `<small>${esc(t[1])}</small>`, t => t[0]], ["Type", t => t[2] === "Put" ? "Put (gains if it falls)" : "Call (gains if it rises)", t => t[2]], ["Value", t => money(t[3]), t => t[3], 1]], {sort: 2, step: 20})}`;
  } else if (r.k === "insider") {
    h += `<div class="facts">${fact(money(r.vol), "bought in a year")}${fact(money(r.sold), "sold in a year")}${r.n1 ? fact(signed(r.avg1), "points vs S&amp;P per purchase, so far") : ""}</div>${table(d.trades, [["Stock", t => stock(t[2]) + `<small>${esc(t[3])}</small>`, t => t[2]], ["What", t => word(t[4]) + (t[10] ? "<small>Pre-scheduled plan</small>" : ""), t => t[4]], ["Value", t => t[5] == null ? ODD : money(t[5]), t => t[5], 1], ["Shares", t => nf(t[6]), t => t[6], 1], ["Price", t => t[7] == null ? "" : "$" + nf(t[7], 2), t => t[7], 1], ["Owned after", t => nf(t[11]), t => t[11], 1], ["Traded", t => day(t[1]), t => t[1], 1], ["Made public", t => day(t[0]), t => t[0], 1], ["Source", t => link(t[8])]], {csv: 1})}`;
  } else h += table(d.trades, [["Stock", t => (stock(t[2]) || "") + `<small>${esc(t[3])}</small>`, t => t[2] || t[3]], ["Report", t => esc(t[4]), t => t[4]], ["Owns", t => t[5] == null ? "" : nf(t[5], 1) + "%", t => t[5], 1], ["Shares", t => nf(t[6]), t => t[6], 1], ["Made public", t => day(t[0]), t => t[0], 1], ["Source", t => link(t[7])]], {csv: 1});
  main.innerHTML = h;
  if ($("#clone")) $("#clone").onclick = async () => {
    const cash = +$("#cash").value.replace(/[^\d.]/g, "") || 0, px = Object.fromEntries((await rows("stocks.json")).map(s => [s.t, s.p])), l = d.trades.filter(t => t[3] > 0 && px[t[0]]), sum = l.reduce((a, t) => a + t[4], 0);
    $("#cloned").innerHTML = table(l.map(t => ({t: t[0], n: t[1], w: t[4] / sum, v: cash * t[4] / sum, p: px[t[0]]})), [["Stock", x => stock(x.t) + `<small>${esc(x.n)}</small>`, x => x.t], ["Share", x => nf(100 * x.w, 1) + "%", x => x.w, 1], ["Amount", x => "$" + nf(x.v, 2), x => x.v, 1], ["Price", x => "$" + nf(x.p, 2), x => x.p, 1], ["Shares", x => nf(x.v / x.p, 3), x => x.v / x.p, 1]], {sort: 1, step: 25, csv: 1}) + `<p class="mute">Uses the latest prices and the shown holdings, scaled to 100%. Nothing is bought for you.</p>`;
  };
};

pages.t = async t => {
  const [d] = await need([shard("stocks", t)]), r = d && (d.r ?? (await need([rows("stocks.json")]))[0].find(x => x.t === t));
  if (!r || !d) return missing();
  const c = d.congress || [], x9 = d.executive || [], f = d.funds || [], n = d.insiders || [], a = d.stakes || [];
  let h = `<div class="top"><div><small>${esc(r.t)}${r.sec ? ", " + esc(r.sec) : ""}</small><h1>${esc(r.n)}</h1></div>${star("t:" + t)}</div>
  <div class="facts">${fact(r.p == null ? "" : "$" + nf(r.p, 2), "latest price")}${fact(r.m1 == null ? "" : signed(r.m1, 1, "%"), "1 month")}${fact(r.y1 == null ? "" : signed(r.y1, 1, "%"), "1 year")}${fact(r.sc, "agreement score, of 100")}${fact(nf(r.fh), "fund managers hold it")}${fact(r.si ? nf(r.sd, 1) : "", "days to cover short sales")}${fact(money(r.gc), "federal contracts, 1 year")}${fact(money(r.lb), "lobbying, last quarter")}</div>`;
  if (d.px) { const [s, e, v] = d.px, A = +new Date(s + "T12:00"), Z = +new Date(e + "T12:00"), ds = v.map((_, i) => new Date(A + (Z - A) * i / (v.length - 1)).toISOString().slice(0, 10)); h += `<h2>Price, adjusted for dividends and splits</h2>${chart([v], ds, [t])}`; }
  if (d.alerts?.length) h += `<h2>Alerts</h2>${table(d.alerts, [["What", x => `${word(x[2])}<small>${HINT[x[1]]}</small>`], ["Why", x => esc(x[3]) + (x[4] ? `<small>${esc(x[4])}</small>` : "")], ["Who", x => x[5].map(w => person(w[0], w[1])).join(", ")], ["Public since", x => day(x[0]), x => x[0], 1]], {step: 10})}`;
  if (c.length) h += `<h2>Congress, past three years</h2>${table(c, [["Member", x => `<b>${person(x[1], x[2])}</b> <small>${esc(x[7])}</small>`, x => x[2]], ["What", x => word(x[3]), x => x[3]], ["Amount", x => range(x[4], x[5]), x => x[4], 1], ["Made public", x => day(x[0]), x => x[0], 1], ["Source", x => link(x[6])]], {step: 15, csv: 1})}`;
  if (x9.length) h += `<h2>Trump and administration, past three years</h2>${table(x9, [["Official", x => `<b>${person(x[1], x[2])}</b><small>${esc(x[7])}</small>`, x => x[2]], ["What", x => word(x[3]) + (x[8] > 1 ? `<small>${nf(x[8])} trades</small>` : ""), x => x[3]], ["Amount", x => range(x[4], x[5]), x => x[4], 1], ["Made public", x => day(x[0]), x => x[0], 1], ["Source", x => link(x[6])]], {step: 15, csv: 1})}`;
  if (d.posts?.length) h += `<h2>Trump's posts naming it</h2><p class="mute">${POSTNOTE}</p>${table(d.posts.map(x => x.slice(1)), namedCols().filter(c => c[0] !== "Stock"), {step: 10, csv: 1})}`;
  if (n.length) h += `<h2>Company insiders, past year</h2>${table(n, [["Insider", x => `<b>${person(x[1], x[2])}</b><small>${esc(x[3])}</small>`, x => x[2]], ["What", x => word(x[4]) + (x[8] ? "<small>Pre-scheduled plan</small>" : ""), x => x[4]], ["Value", x => x[5] == null ? ODD : money(x[5]), x => x[5], 1], ["Price", x => x[6] == null ? "" : "$" + nf(x[6], 2), x => x[6], 1], ["Made public", x => day(x[0]), x => x[0], 1], ["Source", x => link(x[7])]], {step: 15, csv: 1})}`;
  if (a.length) h += `<h2>Owners above 5%, past year</h2>${table(a, [["Owner", x => `<b>${person(x[1], x[2])}</b>`, x => x[2]], ["Report", x => esc(x[3]), x => x[3]], ["Owns", x => x[4] == null ? "" : nf(x[4], 1) + "%", x => x[4], 1], ["Made public", x => day(x[0]), x => x[0], 1], ["Source", x => link(x[5])]], {step: 15})}`;
  if (f.length) h += `<h2>Fund managers</h2><p class="mute">Last quarter, ${nf(r.fn)} of all managers started a position and ${nf(r.fx)} sold out. Shown: the largest holders, the biggest changes and every tracked manager who bought it new.</p>${table(f, [["Manager", x => `<b>${person(x[0], x[1])}</b>${x[7] ? "<small>Tracked</small>" : ""}`, x => x[1]], ["Change", x => `${ACT[x[4]]}${x[5] == null || x[4] === "held" || x[4] === "exit" ? "" : " " + signed(x[5], 0, "%")}`, x => x[6]], ["Share of their portfolio", x => nf(x[3], 1) + "%", x => x[3], 1], ["Value", x => money(x[2]), x => x[2], 1]], {sort: 2, step: 25, csv: 1})}`;
  main.innerHTML = h;
};

const sname = ["Stock", r => stock(r.t) + `<small>${esc(r.n)}</small>`, r => r.t], price = ["1 month", r => signed(r.m1, 1, "%"), r => r.m1, 1];
const PRE = {
  agree: ["Several groups buying", r => r.src >= 2, [["Score", r => r.sc, r => r.sc, 1], ["Groups", r => r.src, r => r.src, 1], ["Tracked funds adding", r => nf(r.tn + r.ta), r => r.tn + r.ta, 1], ["Congress buyers", r => r.cb || "", r => r.cb, 1], ["Insider buying", r => r.iv ? money(r.iv) : "", r => r.iv, 1], price], 1],
  funds: ["Fund managers", r => r.fh, [["Managers holding", r => nf(r.fh), r => r.fh, 1], ["Tracked holding", r => nf(r.th), r => r.th, 1], ["Tracked: new", r => nf(r.tn), r => r.tn, 1], ["Added", r => nf(r.ta), r => r.ta, 1], ["Reduced", r => nf(r.tc), r => r.tc, 1], ["Sold out", r => nf(r.tx), r => r.tx, 1], ["Net bought, all", r => money(r.ff), r => r.ff, 1], price], 2],
  congress: ["Congress", r => r.cb || r.cs, [["Members buying, 90 days", r => r.cb, r => r.cb, 1], ["Members selling", r => r.cs, r => r.cs, 1], price, ["1 year", r => signed(r.y1, 1, "%"), r => r.y1, 1]], 1],
  admin: ["Administration", r => r.eb || r.es, [["Net bought, 90 days", r => (r.en < 0 ? "−" : "") + money(Math.abs(r.en)), r => r.en, 1], ["Officials buying", r => r.eb, r => r.eb, 1], ["Officials selling", r => r.es, r => r.es, 1], price, ["1 year", r => signed(r.y1, 1, "%"), r => r.y1, 1]], 1],
  insiders: ["Insiders", r => r.iv || r.isv, [["Insiders buying, 90 days", r => r.ib, r => r.ib, 1], ["Bought", r => money(r.iv), r => r.iv, 1], ["Sold", r => money(r.isv), r => r.isv, 1], ["Top executives buying", r => r.ceo, r => r.ceo, 1], price], 2],
  price: ["Price", r => r.p, [["Price", r => "$" + nf(r.p, 2), r => r.p, 1], ["1 week", r => signed(r.d5, 1, "%"), r => r.d5, 1], price, ["3 months", r => signed(r.m3, 1, "%"), r => r.m3, 1], ["1 year", r => signed(r.y1, 1, "%"), r => r.y1, 1], ["From 1-year high", r => signed(r.hi, 1, "%"), r => r.hi, 1]], 5],
  short: ["Short interest", r => r.si, [["Days to cover", r => nf(r.sd, 1), r => r.sd, 1], ["Shares sold short", r => nf(r.si), r => r.si, 1], ["Change", r => signed(r.sg, 1, "%"), r => r.sg, 1], price], 2],
  gov: ["Contracts and lobbying", r => r.gc || r.lb, [["Federal contracts, 1 year", r => money(r.gc), r => r.gc, 1], ["Lobbying, last quarter", r => money(r.lb), r => r.lb, 1], ["Congress buyers", r => r.cb || "", r => r.cb, 1], price], 1]};
pages.stocks = async () => {
  const [all] = await need([rows("stocks.json")]);
  main.innerHTML = `<h1>Stock screener</h1><div class="bar" id="pre">${Object.entries(PRE).filter(([, p]) => all.some(p[1])).map(([k, p]) => `<button data-k="${k}">${p[0]}</button>`).join("")}</div>
  <div class="bar"><label>Tracked funds holding, at least <input id="fth" inputmode="numeric" style="width:70px"></label><label>Congress buyers, at least <input id="fcb" inputmode="numeric" style="width:70px"></label><label>Below 1-year high by % <input id="fhi" inputmode="numeric" style="width:70px"></label><input type="search" id="sq" placeholder="Name or ticker" aria-label="Name or ticker"></div><p class="mute" id="note"></p><div id="list"></div>`;
  const val = i => +$(i).value || 0;
  const show = () => {
    const p = PRE[S.preset], q = typed($("#sq").value);
    for (const b of $("#pre").children) b.setAttribute("aria-pressed", b.dataset.k === S.preset);
    $("#note").textContent = S.preset === "agree" ? "The score adds up to 25 points for each group that is buying on balance: tracked funds, Congress, insiders and activists. It shows where they agree. It hasn't been tested as a predictor of returns." : "";
    $("#list").innerHTML = table(all.filter(r => p[1](r) && r.th >= val("#fth") && r.cb >= val("#fcb") && (!val("#fhi") || r.hi != null && r.hi <= -val("#fhi")) && q(r.t + " " + r.n)), [sname, ...p[2]], {sort: p[3], csv: 1, empty: "No stocks match."});
  };
  $("#pre").onclick = e => { const b = e.target.closest("[data-k]"); if (b) { S.preset = b.dataset.k; show(); } };
  for (const i of ["#fth", "#fcb", "#fhi", "#sq"]) $(i).oninput = show;
  show();
};

const HINT = {heavy: "Heavy hitters", groups: "Several groups", contract: "Before a contract", committee: "Committee overlap", size: "Unusual size", first: "First in years", insiders: "Insiders together", chief: "Chief executives"};
const TOLD = {good: ["buy", "Beat it, hard to call luck"], maybe: ["", "Ahead, but could be luck"], even: ["mute", "About the same"], bad: ["sell", "Didn't beat it"], early: ["mute", "Too early to tell"]};
const hits6 = r => r?.m6 == null ? "" : `${signed(r.m6)} points vs S&amp;P after six months`;
pages.alerts = async () => {
  const [d] = await need([load("signals.json")]), card = Object.fromEntries(d.card.map(r => [r.key, r])), kinds = Object.keys(HINT).filter(k => d.alerts.some(a => a.kind === k));
  main.innerHTML = `<h1>Alerts</h1><p class="mute">Unusual patterns in newly disclosed trades from the past 120 days. New ones are emailed to the site's owner after each daily update. The <a href="#report">report card</a> shows how each kind has done.</p>
  <div class="bar" id="kinds"><button data-k="">All</button>${kinds.map(k => `<button data-k="${k}">${HINT[k]}</button>`).join("")}</div><p class="mute" id="note"></p><div id="list"></div>`;
  const show = () => {
    for (const b of $("#kinds").children) b.setAttribute("aria-pressed", b.dataset.k === (S.hint || ""));
    const r = card[S.hint]; $("#note").innerHTML = r ? `${esc(r.about)} Past result: ${hits6(r) || "not enough history"}. <b class="${TOLD[r.verdict][0]}">${TOLD[r.verdict][1]}</b>.` : "";
    $("#list").innerHTML = table(d.alerts.filter(a => !S.hint || a.kind === S.hint), [["Stock", a => `${stock(a.t)}<small>${esc(d.names[a.t] || "")}</small>`, a => a.t], ["What", a => `${word(a.side)}<small>${HINT[a.kind]}</small>`, a => a.kind], ["Why", a => `${esc(a.title)}${a.why ? `<small>${esc(a.why)}</small>` : ""}`],
      ["Who, with their record", a => a.who.slice(0, 5).map(w => person(w.id, w.n) + (w.rec == null ? "" : " " + signed(w.rec))).join(", ") + (a.who.length + a.more > 5 ? ` and ${a.who.length + a.more - 5} more` : "")], ["Public since", a => day(a.date), a => a.date, 1]], {csv: 1, step: 50, empty: "No alerts of this kind lately."}) + `<p class="mute">The number after a name is their record: how many points their earlier purchases ran ahead of the S&amp;P 500 over six months, on average, pulled towards zero when there are few. People with fewer than 20 finished purchases have no number.</p>`;
  };
  $("#kinds").onclick = e => { const b = e.target.closest("[data-k]"); if (b) { S.hint = b.dataset.k; show(); } };
  show();
};

pages.report = async () => {
  const [{card}] = await need([load("signals.json")]), good = card.filter(r => r.verdict === "good").length, gap = k => [r => signed(r[k]), r => r[k], 1];
  main.innerHTML = `<h1>Report card</h1><p class="mute">Would each signal have made money? Every time it went off in the past, this buys the stock at the next close after the news was public and compares it with the S&amp;P 500, dividends included.</p>
  <p><b>${good ? `${good} of ${card.length} signals did better than luck explains.` : `None of the ${card.length} signals has done better than luck could explain.`}</b></p>
  ${table(card, [["Signal", r => `<b>${esc(r.name)}</b><small>${esc(r.about)}</small>`], ["Verdict", r => `<b class="${TOLD[r.verdict][0]}">${r.verdict === "bad" && r.side === "sell" ? "The stocks didn't fall behind" : TOLD[r.verdict][1]}</b>`, r => ["bad", "even", "early", "maybe", "good"].indexOf(r.verdict)], ["Times", r => `${nf(r.n)}<small>since ${(r.first || "").slice(0, 4)}</small>`, r => r.n, 1],
    ["3 months vs S&amp;P", ...gap("m3")], ["6 months", ...gap("m6")], ["Typical one, 6 months", ...gap("mid")], ["1 year", ...gap("m12")], ["Worked", r => r.win == null ? "" : nf(r.win) + "%", r => r.win, 1], ["Chance luck does as well", r => r.luck == null ? "" : (r.luck < 1 ? "under 1" : nf(r.luck)) + "%", r => r.luck, 1]])}
  <h2>How to read it</h2><p>The columns are percentage points ahead of or behind the S&amp;P 500, averaged over every time the signal went off. For selling, a minus means the stocks did worse after the sale, so the signal worked. “Typical one” is the middle result: when it is far below the average, a few big winners did most of the work. “Worked” is the share of times it was right after six months.</p>
  <p>With ${card.length} signals tested, about one would look good by luck alone, so “hard to call luck” takes a chance below ${nf(5 / card.length, 1)}% and a lead in both the first and second half of the period.</p>
  <p>These results lean optimistic. Many companies that were bought out or went under have no price history, costs and taxes aren't counted, and the list of tracked managers was drawn up knowing who had lasted. Track records only use purchases that had already played out at the time.</p>`;
};

pages.signals = async () => {
  const [all, meta] = await need([rows("stocks.json"), load("meta.json")]);
  const group = (n, b, s, i) => [n, r => `${nf(r[b])} / ${nf(r[s])}`, r => r[b] / (r[s] || 1), 1], bySec = Object.values(all.reduce((o, r) => { if (r.sec) { const x = o[r.sec] ??= {n: r.sec, cb: 0, cs: 0, fb: 0, fs: 0, iv: 0, isv: 0, en: 0}; x.cb += r.cb; x.cs += r.cs; x.fb += r.tn + r.ta; x.fs += r.tc + r.tx; x.iv += r.iv || 0; x.isv += r.isv || 0; x.en += r.en || 0; } return o; }, {}));
  const box = (title, text, f, by, cols) => { const l = all.filter(f).sort((a, b) => by(b) - by(a)).slice(0, 40); return l.length ? `<section><h2>${title}</h2><p class="mute">${text}</p>${table(l, [sname, ...cols], {step: 8})}</section>` : ""; };
  const R = (n, f) => [n, r => f(r), r => f(r), 1];
  main.innerHTML = `<h1>Where the buying is</h1><p class="mute">Lists of what each group bought lately. In our own tests, copying whole groups didn't beat the S&amp;P 500, so treat these as ideas to look into.</p><div class="two">
  ${box("Several groups at once", "At least two groups are buying on balance.", r => r.src >= 2, r => r.sc, [R("Score", r => r.sc), R("Groups", r => r.src)])}
  ${box("New favorites of tracked managers", `Most new positions in the quarter ending ${day(meta.quarter)}.`, r => r.tn >= 3, r => r.tn, [R("New", r => r.tn), R("Sold out", r => r.tx)])}
  ${box("Double downs", "Tracked managers who raised a holding by half or more, to at least 3% of their portfolio.", r => r.dd > 0, r => r.dd, [R("Managers", r => r.dd), R("Tracked holding", r => r.th)])}
  ${box("Most owned by tracked managers", "The consensus holdings.", r => r.th > 5, r => r.th, [R("Tracked holding", r => r.th), R("Adding", r => r.tn + r.ta), R("Trimming", r => r.tc + r.tx)])}
  ${box("Bought by Congress", "Members who disclosed a purchase in the past 90 days.", r => r.cb >= 2, r => r.cb - r.cs / 1000, [R("Buying", r => r.cb), R("Selling", r => r.cs)])}
  ${box("Bought by Trump and his administration", "Largest purchases minus sales in reports made public in the past 90 days, from the middle of each dollar range.", r => r.en > 0, r => r.en, [["Net bought", r => money(r.en), r => r.en, 1], price])}
  ${box("Insiders buying together", "Three or more insiders bought within 30 days.", r => r.ic >= 3, r => r.ic, [R("Insiders", r => r.ic), ["Bought", r => money(r.iv), r => r.iv, 1]])}
  ${box("Chief executives and finance chiefs buying", "Top executives who bought in the past 90 days.", r => r.ceo > 0, r => r.iv, [R("Executives", r => r.ceo), ["Insider buying", r => money(r.iv), r => r.iv, 1]])}
  ${box("Activist targets", "Companies where someone reported an activist stake in the past year.", r => r.ad > 0, r => r.ad, [R("Activists", r => r.ad), price])}
  ${box("Heavily shorted, with buyers", "At least 8 days to cover, and tracked funds adding.", r => r.sd >= 8 && r.tn + r.ta > r.tc + r.tx, r => r.sd, [["Days to cover", r => nf(r.sd, 1), r => r.sd, 1], price])}
  ${bySec.length ? `<section><h2>By sector</h2><p class="mute">Purchases against sales: Congress and insiders over the past 90 days, tracked managers last quarter.</p>${table(bySec, [["Sector", r => `<b>${esc(r.n)}</b>`, r => r.n], group("Congress", "cb", "cs"), group("Managers", "fb", "fs"), ["Insiders bought", r => money(r.iv), r => r.iv, 1], ["Administration, net", r => (r.en < 0 ? "−" : "") + money(Math.abs(r.en)), r => r.en, 1]], {sort: 1, step: 11})}</section>` : ""}
  ${box("Sold by tracked managers", "Most managers selling out completely.", r => r.tx >= 3, r => r.tx, [R("Sold out", r => r.tx), R("New", r => r.tn)])}</div>`;
};

pages.backtest = async () => {
  const [B, buf] = await need([load("backtest.json"), load("prices.bin", "arrayBuffer")]), P = new Float32Array(buf), W = B.weeks.length, spy = B.tickers.indexOf("SPY");
  main.innerHTML = `<h1>Test a copying rule</h1><p class="mute">Copies purchases disclosed by Congress or the administration over the past five years, one equal amount each, using the first weekly price after each filing.</p>
  <div class="bar"><label>Who <select id="bw"><option value="">All of Congress</option><option value="D">Democrats</option><option value="R">Republicans</option><option value="House">House</option><option value="Senate">Senate</option><option value="Administration">Trump and administration</option>${watch.size ? '<option value="watch">Who I follow</option>' : ""}${B.people.map(p => [p[1], p[0]]).sort().map(p => `<option value="${esc(p[1])}">${esc(p[0])}</option>`).join("")}</select></label>
  <label>Sell <select id="bh"><option value="0">when they do</option><option value="13">after 3 months</option><option value="26">after 6 months</option><option value="52" selected>after 1 year</option><option value="104">after 2 years</option></select></label>
  <label>Trades of at least <select id="bm"><option value="0">any size</option><option value="15001">$15K</option><option value="50001">$50K</option><option value="250001">$250K</option></select></label>
  <label>Cost per trade % <input id="bc" value="0.1" inputmode="decimal" style="width:80px"></label></div><div id="res"></div>`;
  const run = () => {
    const w = $("#bw").value, hold = +$("#bh").value, min = +$("#bm").value, cost = (+$("#bc").value || 0) / 100;
    const ok = B.people.map(p => !w && p[3] !== "Administration" || p[0] === w || p[2] === w || p[3] === w || w === "watch" && watch.has(p[0]));
    const sells = {}; if (!hold) for (const [k, p, t, b] of B.trades) if (!b) (sells[p + "," + t] ??= []).push(k);
    const now = new Float64Array(W), was = new Float64Array(W), fee = new Float64Array(W); let n = 0, wins = 0, sum = 0;
    for (const [k, p, t, b, l] of B.trades) {
      if (!b || !ok[p] || l < min) continue;
      const o = t * W, p0 = P[o + k]; if (!p0) continue;
      let e = hold ? Math.min(W - 1, k + hold) : sells[p + "," + t]?.find(x => x > k) ?? W - 1;
      let last = k; for (let i = k + 1; i <= e && P[o + i]; i++) { was[i] += P[o + i - 1] / p0; now[i] += P[o + i] / p0; last = i; }
      if (last === k) continue;
      fee[k + 1] += cost; if (last < W - 1) fee[last] += cost * P[o + last] / p0;
      const g = P[o + last] / p0 - P[spy * W + last] / P[spy * W + k]; n++; sum += g; wins += g > 0;
    }
    const s = was.findIndex(v => v > 0); if (s < 0) { $("#res").innerHTML = `<p class="mute">No purchases match.</p>`; return; }
    const a = [100], b = [100], d = [B.weeks[s - 1]]; let peak = 100, dip = 0;
    for (let i = s; i < W; i++) { const r = was[i] ? (now[i] - fee[i]) / was[i] : 1; a.push(a.at(-1) * r); b.push(b.at(-1) * P[spy * W + i] / P[spy * W + i - 1]); d.push(B.weeks[i]); peak = Math.max(peak, a.at(-1)); dip = Math.min(dip, a.at(-1) / peak - 1); }
    const y = (a.length - 1) * 5 / 252, yr = v => y > 1 ? 100 * ((v / 100) ** (1 / y) - 1) : v - 100;
    $("#res").innerHTML = `<div class="facts">${fact(nf(yr(a.at(-1)), 1) + "%", y > 1 ? "a year, copying" : "total, copying")}${fact(nf(yr(b.at(-1)), 1) + "%", "S&amp;P 500")}${fact(signed(yr(a.at(-1)) - yr(b.at(-1))), "points difference")}${fact(nf(100 * dip) + "%", "worst drop")}${fact(nf(n), "purchases copied")}${fact(nf(100 * wins / n) + "%", "of purchases beat the S&amp;P")}${fact(signed(100 * sum / n), "points per purchase")}</div>${chart([a, b], d, ["Copying", "S&P 500"])}
    <p class="mute" style="margin-top:14px">Growth of $100. Idle cash earns nothing, taxes aren't counted, and stocks that have since been delisted are often missing, which can flatter the result. A rule that looks good here may only be lucky, especially with few purchases.</p>`;
  };
  for (const i of ["#bw", "#bh", "#bm"]) $(i).onchange = run; $("#bc").oninput = run; run();
};

pages.watchlist = async () => {
  const got = await need([load("feed.json"), ...[...watch].map(id => id.startsWith("t:") ? shard("stocks", id.slice(2)) : shard("people", id))]), feed = got.shift(), each = got.map(d => d?.r).filter(Boolean), P = each.filter(r => r.id), T = each.filter(r => !r.id);
  main.innerHTML = `<h1>Watchlist</h1>` + (P.length + T.length ? `<h2>New from who you follow</h2>${table(feed.filter(r => watch.has(r[2]) || watch.has("t:" + r[5])), feedCols(), {step: 25, empty: "Nothing new lately."})}
  ${P.length ? `<h2>People and firms</h2>${table(P, [["Name", who, r => r.n], ["Type", r => KIND[r.k], r => r.k], ["Last filed", r => day(r.last), r => r.last, 1], ["", r => star(r.id)]])}` : ""}${T.length ? `<h2>Stocks</h2>${table(T, [sname, ["Price", r => r.p == null ? "" : "$" + nf(r.p, 2), r => r.p, 1], price, ["Score", r => r.sc, r => r.sc, 1], ["", r => star("t:" + r.t)]])}` : ""}`
    : `<p>Open any person or stock and press Follow. They'll be listed here with everything new they disclose. The list is kept in this browser only.</p>`);
};

pages.about = async () => {
  const [m] = await need([load("meta.json")]);
  main.innerHTML = `<h1>Sources and updates</h1><p class="mute">Last rebuilt ${new Date(m.built).toLocaleString("en-US", {dateStyle: "medium", timeStyle: "short"})}.</p>
  ${table(m.sources, [["Source", r => `<b><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.name)}</a></b>`], ["Status", r => r.ok ? '<span class="buy">Working</span>' : '<span class="sell">Needs attention</span>'], ["Newest data", r => esc(/^\d{4}-\d\d-\d\d$/.test(r.newest) ? day(r.newest) : r.newest || "None yet"), null, 1], ["Records", r => nf(r.rows), null, 1]])}
  <h2>Get alerts</h2><p>Add one of these to any feed reader, or to a free service that turns feeds into email: ${["all", "signal", "congress", "executive", "post", "fund", "insider", "activist"].map(k => `<a href="data/alerts-${k}.xml">${{all: "everything", signal: "heavy hitters and several groups at once", congress: "Congress", executive: "Trump and administration", post: "companies Trump posts about", fund: "fund managers", insider: "insiders", activist: "5%+ owners"}[k]}</a>`).join(", ")}.</p>
  <h2>Good to know</h2><p>Members of Congress have up to 45 days to disclose a trade and report only a dollar range. Funds report holdings once a quarter, up to 45 days after it ends. Insiders have two business days.</p>
  <p>The Senate's site shows a filing only after you accept its terms, so a Senate “Filing” link may open that page first. Accept, then open the link again.</p>
  <p>Congress records come from the House Clerk directly and from the <a href="https://huggingface.co/datasets/austin-starks/congressional-stock-trades">Congressional Stock Trades</a> dataset. Fund holdings come from the <a href="https://huggingface.co/datasets/ZipLime/institutional-portfolio-13f">ZipLime 13F</a> dataset. The administration's trades come from Office of Government Ethics reports as read by <a href="https://github.com/tbrown034/open-cabinet">Open Cabinet</a> (Trevor Brown, MIT licence), which can lag the reports by days or weeks. Trump's posts come from <a href="https://www.trumpstruth.org">Trump's Truth</a>, a project of Defending Democracy Together, and from <a href="https://github.com/stiles/trump-truth-social-archive">CNN's archive</a>. Sectors come from <a href="https://github.com/JerBouma/FinanceDatabase">FinanceDatabase</a> (MIT licence). US law (5 U.S.C. 13107) restricts commercial use of the Congress and administration reports, except by news and communications media for the general public.</p>`;
};

const AI = "https://trade-tracker.infoquery.workers.dev/mcp";      // the address of the lookup program in mcp/, ending in /mcp
pages.connect = async () => {
  if (!AI) return missing();
  main.innerHTML = `<h1>Ask your own AI</h1><p>Connect the tracker to the AI you already use, then ask it things like “What did Nancy Pelosi buy lately?” or “Which funds hold Nvidia?” It looks the answer up here.</p>
  <div class="bar"><input id="aiurl" readonly value="${esc(AI)}" aria-label="Address to paste into your AI" style="flex:1 1 320px;max-width:640px"><button id="aicopy" class="go">Copy address</button></div>
  <p class="mute">No sign-in is needed. Your AI can only read public disclosures: it can't trade, and this site never sees your chats or accounts. The questions use your own AI plan.</p>
  <div class="two"><div><h2>Claude</h2><p>Works on every plan. Free accounts can have one custom connector.</p><ol><li>Open <a href="https://claude.ai/customize/connectors" target="_blank" rel="noopener">Connectors</a>.</li><li>Press Add, then Add custom connector.</li><li>Paste the address, choose No sign-in, and press Add.</li></ol></div>
  <div><h2>ChatGPT</h2><p>On the web, with a paid plan. Not every plan has it.</p><ol><li>In Settings, under Security and login, turn on Developer mode.</li><li>Open <a href="https://chatgpt.com/plugins" target="_blank" rel="noopener">Plugins</a>, press the plus button and add a custom MCP server.</li><li>Paste the address, choose No authentication, create the plugin and install it.</li></ol></div>
  <div><h2>Gemini</h2><p>For personal accounts in the US, in English, 18 or over. Set it up on the web.</p><ol><li>In <a href="https://gemini.google.com" target="_blank" rel="noopener">Gemini</a>, open Settings, then Connected Apps.</li><li>Under Custom apps, choose Add a custom app.</li><li>Paste the address, press Next and follow the steps.</li></ol></div>
  <div><h2>Any other AI</h2><p>Paste the address wherever it accepts a remote MCP server.</p></div></div>
  <p class="note">AI assistants make mistakes. Check the filing before you rely on an answer, and don't treat one as advice to buy or sell.</p>`;
  $("#aicopy").onclick = e => navigator.clipboard.writeText(AI).then(() => e.target.textContent = "Copied", () => { $("#aiurl").select(); e.target.textContent = "Press Ctrl+C"; });
};

/* ---- Trump's posts. A company row: [post id, day, time, ticker, where, tone, text, archive page, deleted, moves, bought, sold] */
const POSTNOTE = "Moves run from the last close before the post to the next close, and to 5 and 21 trading days later, with the S&amp;P 500 in brackets. A move after a post doesn't show that the post caused it.";
const WHERE = {own: "", shared: "Quoted or reposted", media: "In a video or picture he shared"}, TONE = {1: '<span class="buy">Positive</span>', "-1": '<span class="sell">Critical</span>', 0: '<span class="mute">Neutral</span>'};
const clock = s => { const [h, m] = s.split(":"); return `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"} ET`; };
const postLinks = (id, page, gone) => [gone ? "" : `<a href="https://truthsocial.com/@realDonaldTrump/${esc(id)}" target="_blank" rel="noopener">Post</a>`, page ? `<a href="https://www.trumpstruth.org/statuses/${esc(page)}" target="_blank" rel="noopener">Archive</a>` : ""].filter(Boolean).join("<br>");
const move = (a, b) => a == null ? "" : `${signed(a, 1, "%")}<small>(${b > 0 ? "+" : b < 0 ? "−" : ""}${nf(Math.abs(b), 1)}%)</small>`;
const goneTag = g => g ? `<small class="sell">Deleted${/^\d{4}/.test(g) ? ", noticed " + day(g.slice(0, 10)) : ""}</small>` : "";
const namedCols = () => [["Stock", x => stock(x[3]), x => x[3]], ["What he posted", x => esc(x[6]) + (WHERE[x[4]] ? `<small>${WHERE[x[4]]}</small>` : "") + goneTag(x[8])], ["Tone (guess)", x => TONE[x[5]], x => x[5]], ["Next close", x => move(x[9][0], x[9][1]), x => x[9][0], 1], ["5 days", x => move(x[9][2], x[9][3]), x => x[9][2], 1], ["21 days", x => move(x[9][4], x[9][5]), x => x[9][4], 1],
  ["His accounts", x => (x[10] ? `<span class="buy">Bought before</span><small>${range(x[10].low, x[10].high)} in ${nf(x[10].n)} trade${x[10].n > 1 ? "s" : ""}, last on ${day(x[10].last)}. ${x[10].filed <= x[1] ? "Already public" : "Made public later, " + day(x[10].filed)}</small>` : "") + (x[11] ? `<span class="sell">Sold after</span><small>first on ${day(x[11].first)}</small>` : ""), x => x[10] ? x[10].low : null], ["Posted", x => `${day(x[1])}<small>${clock(x[2])}</small>`, x => x[1] + x[2], 1], ["Source", x => postLinks(x[0], x[7], x[8])]];
pages.posts = async () => {
  const [d] = await need([load("posts.json")]), said = d.named.filter(x => x[4] !== "media"), T = S.posts ??= {tab: "named", q: "", topic: "", show: ""};
  main.innerHTML = `<h1>Trump's posts</h1><p class="mute">Every Truth Social post since ${day(d.first)}, the companies he names, and how those stocks moved next.</p>
  <div class="facts">${fact(nf(d.count), "posts kept")}${fact(nf(d.month), "in the past 30 days")}${fact(nf(d.removed), "since deleted")}${fact(nf(new Set(said.map(x => x[3])).size), "listed companies named")}${fact(nf(said.filter(x => x[10]).length), "mentions within 90 days after his accounts bought")}</div>
  <div class="bar" id="kinds"><button data-k="named">Companies he named</button><button data-k="all">All posts</button><button data-k="gone">Deleted posts</button></div><div class="bar" id="opts"></div><p class="mute" id="note"></p><div id="list"></div>`;
  const text = x => { const t = x[4] || (x[5] ? "" : x[13] ? "Picture or video" : ""), cut = t.length > 420; return (cut ? `<details><summary>${esc(t.slice(0, 420))}…</summary>${esc(t.slice(420))}</details>` : esc(t)) + (x[5] ? `<small>${x[3] === "repost" ? "Reposted" : "Quoted"} ${esc(x[6])}: ${esc(x[5].slice(0, 300))}${x[5].length > 300 ? "…" : ""}</small>` : "") + (x[12] ? `<details><summary><small style="display:inline">What the video or picture says</small></summary><small>${esc(x[12])}</small></details>` : "") + goneTag(x[8]); };
  const cols = [["Post", text], ["Companies and topics", x => [...x[10].map(stock), ...x[11].map(esc)].join(", ")], ["S&amp;P 500, next close", x => signed(x[14], 1, "%"), x => x[14], 1], ["Likes", x => nf(x[9]), x => x[9], 1], ["Posted", x => `${day(x[1])}<small>${clock(x[2])}</small>`, x => x[1] + x[2], 1], ["Source", x => postLinks(x[0], x[7], x[8])]];
  const here = turn; let turnNo = 0;
  const show = async () => {
    const me = ++turnNo, q = T.q.trim().toLowerCase();
    for (const b of $("#kinds").children) b.setAttribute("aria-pressed", b.dataset.k === T.tab);
    if (T.tab === "named") {
      $("#note").innerHTML = POSTNOTE + (d.overlap ? ` His accounts had bought the company in the 90 days before ${nf(100 * d.overlap[0])}% of these posts. On randomly picked post dates it would be ${nf(100 * d.overlap[1])}%, ${d.overlap[0] - d.overlap[1] < .1 ? "so the overlap looks like chance: they trade thousands of stocks." : "so it is more than chance alone would give."}` : "");
      $("#list").innerHTML = table((T.show === "all" ? d.named : said).filter(x => (T.show !== "own" || x[10]) && (!q || (x[3] + " " + x[6]).toLowerCase().includes(q))), namedCols(), {csv: 1, step: 50, empty: "No posts match."});
      return;
    }
    const every = q || T.topic || T.tab === "gone", years = every ? d.years : d.years.slice(0, 1);
    $("#note").textContent = `Loading ${every ? "every post" : "this year's posts"}…`;
    const l = (await Promise.all(years.map(y => load(`posts/${y}.json`)))).flat();
    if (me !== turnNo || here !== turn) return;
    $("#note").textContent = (every ? "Searched every post since 2022." : `Showing ${years[0]}. Search or pick a topic to go back to 2022.`) + ` Words from ${nf(d.read)} videos and pictures are searchable so far.`;
    $("#list").innerHTML = table(l.filter(x => (T.tab !== "gone" || x[8]) && (!T.topic || x[11].includes(T.topic)) && (!q || `${x[4]} ${x[5]} ${x[6]} ${x[10].join(" ")} ${x[12]}`.toLowerCase().includes(q))), cols, {csv: 1, step: 50, empty: "No posts match."});
  };
  const pick = () => {
    $("#opts").innerHTML = (T.tab === "named" ? `<label>Show <select id="show">${[["", "his words, quotes and reposts"], ["own", "only companies his accounts had bought"], ["all", "also videos and pictures he shared"]].map(o => `<option value="${o[0]}"${T.show === o[0] ? " selected" : ""}>${o[1]}</option>`).join("")}</select></label>` : `<label>Topic <select id="topic"><option value="">All topics</option>${["Tariffs and trade", "Interest rates and the Fed", "Stock market", "Oil and energy", "Crypto", "Drug prices", "Chips and AI", "China", "Taxes"].map(t => `<option${T.topic === t ? " selected" : ""}>${t}</option>`).join("")}</select></label>`) + `<input type="search" id="pq" aria-label="Search posts" placeholder="Search posts" value="${esc(T.q)}">`;
    let wait; $("#pq").oninput = e => { T.q = e.target.value; clearTimeout(wait); wait = setTimeout(show, 250); };
    if ($("#show")) $("#show").onchange = e => { T.show = e.target.value; show(); };
    if ($("#topic")) $("#topic").onchange = e => { T.topic = e.target.value; show(); };
    return show();
  };
  $("#kinds").onclick = e => { const b = e.target.closest("[data-k]"); if (b) { T.tab = b.dataset.k; pick(); } };
  await pick();
};

const missing = () => { main.innerHTML = `<h1>Not found</h1><p>There's no page for that here. A stock may be missing because it was bought out or delisted. Try the search box at the top.</p>`; };

/* ---- navigation, search and buttons ---- */
let turn = 0;
async function go() {
  let h = location.hash.slice(1) || "latest";
  try { h = decodeURIComponent(h); } catch {}                    // a broken address leads to "Not found"
  const m = /^([pt])-(.+)$/.exec(h), name = m ? m[1] : h, me = ++turn;
  for (const a of $("#nav").children) a.classList.toggle("on", a.hash === "#" + (name === "p" ? "people" : name === "t" ? "stocks" : name));
  for (const k in tables) delete tables[k];
  main.innerHTML = `<p class="wait">Loading…</p>`; scrollTo(0, 0);
  try { await (Object.hasOwn(pages, name) ? pages[name] : missing)(m?.[2]); } catch (e) { if (me !== turn) return; console.error(e); main.innerHTML = `<h1>Couldn't load this page</h1><p>The data didn't arrive. Check your connection and reload.</p>`; }
  if (me === turn) document.title = ($("h1")?.textContent || "Latest") + " | Trade tracker";
}
addEventListener("hashchange", go);
document.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.sort) { const [id, i] = b.dataset.sort.split(","), t = tables[id]; if (t.sort === +i) t.up = !t.up; else { t.sort = +i; t.up = !t.cols[i][3]; } $("#" + id).innerHTML = draw(id); $("#" + id).querySelector(b.closest(".sortby") ? ".sortby button" : `th [data-sort="${id},${i}"]`)?.focus({preventScroll: true}); }
  if (b.dataset.more) { const t = tables[b.dataset.more]; t.show += Math.max(100, t.step); $("#" + b.dataset.more).innerHTML = draw(b.dataset.more); }
  if (b.dataset.csv) { const t = tables[b.dataset.csv], q = s => /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; exact = true; let text; try { text = [t.cols.map(c => q(plain(c[0]))), ...ordered(t).map(r => t.cols.map(c => q(plain(c[1](r)))))].map(r => r.join(",")).join("\n"); } finally { exact = false; } navigator.clipboard.writeText(text).then(() => b.textContent = "Copied", () => b.textContent = "Copying was blocked"); }
  if (b.dataset.watch) { const i = b.dataset.watch; watch.has(i) ? watch.delete(i) : watch.add(i); store.set("watch", [...watch]); b.setAttribute("aria-pressed", watch.has(i)); b.textContent = watch.has(i) ? "Following" : "Follow"; }
});
document.addEventListener("change", e => {
  const id = e.target.dataset?.by; if (!id) return;
  const t = tables[id]; t.sort = +e.target.value; t.up = t.sort >= 0 && !t.cols[t.sort][3];
  $("#" + id).innerHTML = draw(id); $("#" + id + " select").focus({preventScroll: true});
});
/* Search reads one small file, chosen by the first two letters of the longest typed word: tracker/ai.py makes them. An entry: [id or ticker, name, kind, about, rank] */
const parts = s => fold(s).match(/[a-z0-9]+/g) ?? [];
async function seek(q) {
  let list, want = parts(q);
  try {
    const {common, pairs} = await load("ai/index.json"), some = want.filter(w => w.length > 1), rare = some.filter(w => !common.includes(w));
    const w = (rare.length ? rare : some).sort((a, b) => b.length - a.length)[0], f = w ? w.slice(0, 2) : want.length === 1 ? want[0] + "_" : "";
    list = pairs.includes(f) ? await load(`ai/names/${f}.json`) : [];
  } catch {                                                       // those files can be missing after a run with problems
    const [p, s] = await Promise.all([rows("people.json"), rows("stocks.json")]);
    list = [...s.map(r => [r.t, r.n, "Stock", "", r.fh]), ...p.map(r => [r.id, r.n, KIND[r.k], r.sub, r.star || /cong|exec/.test(r.k) ? 1 : 0])].sort((a, b) => b[4] - a[4]);
  }
  const same = fold(q).trim();
  return list.filter(e => { const mine = parts(`${e[1]} ${e[2] === "Stock" ? e[0] : e[2] === KIND.fund ? e[3] : ""}`); return want.every(w => mine.some(m => m.startsWith(w))); })
    .sort((a, b) => (fold(b[0]) === same) - (fold(a[0]) === same));
}
const find = $("#find"), hits = $("#hits");
find.oninput = async () => {
  const q = find.value.trim(); if (!q) { hits.hidden = true; return; }
  const late = setTimeout(() => { if (find.value.trim() === q) { hits.innerHTML = "<a>Searching…</a>"; hits.hidden = false; } }, 300);
  let html;
  try {
    const all = await seek(q), T = all.filter(e => e[2] === "Stock").slice(0, 6), N = all.filter(e => e[2] !== "Stock").slice(0, 10);
    html = [...T.map(e => `<a href="#t-${esc(e[0])}"><b>${esc(e[0])}</b> ${esc(e[1])}</a>`), ...N.map(e => `<a href="#p-${esc(e[0])}"><b>${esc(e[1])}</b> <small>${esc(e[3] || e[2])}</small></a>`)].join("") || "<a>No match</a>";
  } catch { html = "<a>Search couldn't load. Check your connection and type again.</a>"; }
  clearTimeout(late);
  if (find.value.trim() !== q) return;
  hits.innerHTML = html; hits.hidden = false;
};
find.onkeydown = e => { if (e.key === "Enter") { const a = hits.querySelector("a[href]"); if (a) { location.hash = a.hash; close(); } } if (e.key === "Escape") close(); };
const close = () => { hits.hidden = true; find.value = ""; };
hits.onclick = e => { if (e.target.closest("a[href]")) close(); };
document.addEventListener("click", e => { if (!e.target.closest(".find")) hits.hidden = true; });
go();
}

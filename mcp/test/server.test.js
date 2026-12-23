import assert from "node:assert/strict";
import {test} from "node:test";
import {Client, StreamableHTTPClientTransport} from "@modelcontextprotocol/client";
import worker from "../src/index.js";
import {crc, words} from "../src/data.js";

const today = new Date().toISOString().slice(0, 10);
const P = {name: "Nancy Pelosi", trades: {columns: ["made_public", "ticker"], rows: [[today, "NVDA"], ["2020-01-01", "AAPL"]]}};
const FILES = {
  "index.json": {files: 800, site: "https://site.test/", kinds: {congress: "Congress"}, notes: {congress: "Late."}, common: ["capital"], pairs: ["pe", "na", "nv", "sm", "f_"], updated: "x"},
  "names/pe.json": [["c-P000197", "Nancy Pelosi", "Congress", "D, California", 5]],
  "names/na.json": [["c-P000197", "Nancy Pelosi", "Congress", "D, California", 5]],
  "names/sm.json": [["c-S1", "Adam Smith", "Congress", "D", 4], ["c-S2", "Jason Smith", "Congress", "R", 4]],
  "names/nv.json": [["NVDA", "NVIDIA Corp", "Stock", "", 6]],
  "names/f_.json": [["F", "Ford", "Stock", "", 6]],
  [`people/${crc("c-P000197") % 800}.json`]: {"c-P000197": P},
  [`stocks/${crc("NVDA") % 800}.json`]: {NVDA: {ticker: "NVDA", name: "NVIDIA Corp", congress: {columns: ["name"], rows: [["a"], ["b"]]}}},
  "latest/congress.json": {kind: "Congress", note: "", total: 3, columns: ["made_public", "name", "ticker", "action", "min_dollars", "max_dollars"], rows: [[today, "Nancy Pelosi", "NVDA", "buy", 1001, 15000], [today, "Adam Smith", "AAPL", "sell", 50001, 100000], ["2020-01-01", "Adam Smith", "F", "buy", 1, 2]]}
};
globalThis.fetch = async u => { const f = FILES[String(u).replace("https://data.test/", "")]; return f ? Response.json(f) : new Response("", {status: 404}); };
const env = {DATA: "https://data.test/"};

async function connect(mode) {
  const c = new Client({name: "test", version: "1"}, mode ? {versionNegotiation: {mode}} : undefined);
  await c.connect(new StreamableHTTPClientTransport(new URL("https://tracker.test/mcp"), {fetch: (u, i) => worker.fetch(new Request(u, i), env)}));
  return {c, ask: async (name, args = {}) => { const r = await c.callTool({name, arguments: args}); return r.isError ? r : JSON.parse(r.content[0].text); }};
}

test("splits names and picks files the way tracker/ai.py does", () => {
  assert.equal(crc("123456789"), 0xCBF43926);
  assert.deepEqual(words("José O'Neil, L.P."), ["jose", "oneil", "l", "p"]);
});

for (const mode of [undefined, "auto"])
  test(`answers questions (${mode ?? "older"} clients)`, async () => {
    const {c, ask} = await connect(mode);
    const {tools} = await c.listTools();
    assert.equal(tools.length, 10);
    assert.ok(tools.every(t => t.annotations.readOnlyHint));
    assert.equal((await ask("search", {query: "pelosi"})).results[0].id, "c-P000197");
    assert.equal((await ask("get_person", {person: "Nancy Pelosi", ticker: "nvda"})).trades.matching, 1);
    assert.equal((await ask("get_person", {person: "c-P000197"})).note, "Late.");
    assert.equal((await ask("get_person", {person: "Smith"})).several_match.length, 2);
    assert.equal((await ask("get_stock", {stock: "nvidia", limit: 1})).congress.shown, 1);
    assert.equal((await ask("search", {query: "F"})).results[0].id, "F");
    assert.equal((await ask("latest_trades", {group: "congress"})).matching, 2);
    assert.equal((await ask("latest_trades", {group: "congress", min_dollars: 20000})).rows[0][1], "Adam Smith");
    assert.ok((await ask("get_person", {person: "Zzyzx"})).not_found);
    assert.ok((await ask("alerts")).not_found);
    await c.close();
  });

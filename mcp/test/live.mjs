// Asks the published connection a set of questions: node test/live.mjs https://<address>/mcp questions.json
import {readFileSync} from "node:fs";
import {Client, StreamableHTTPClientTransport} from "@modelcontextprotocol/client";

const [url, file] = process.argv.slice(2), questions = JSON.parse(readFileSync(file));
let failed = 0;
for (const mode of [undefined, "auto"]) {
  const c = new Client({name: "live-test", version: "1"}, mode ? {versionNegotiation: {mode}} : undefined);
  await c.connect(new StreamableHTTPClientTransport(new URL(url)));
  console.log(mode ?? "older", "client,", (await c.listTools()).tools.length, "tools");
  const slow = [];
  await Promise.all([0, 1, 2, 3].map(async k => {
    for (let i = k; i < questions.length; i += 4) {
      const [name, args] = questions[i], t = Date.now();
      try {
        const r = await c.callTool({name, arguments: args}), text = r.content[0].text;
        if (r.isError || text.includes("not_found")) { failed++; console.log("  ?", name, JSON.stringify(args), text.slice(0, 120)); }
      } catch (e) { failed++; console.log("  FAILED", name, JSON.stringify(args), String(e).slice(0, 200)); }
      slow.push(Date.now() - t);
    }
  }));
  slow.sort((a, b) => a - b);
  console.log(`  ${slow.length} answered, typical ${slow[slow.length >> 1]} ms, slowest ${slow.at(-1)} ms`);
  await c.close();
}
console.log("problems:", failed);

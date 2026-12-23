// A read-only connection between the trade tracker and any AI assistant that speaks MCP.
import {createMcpHandler} from "@modelcontextprotocol/server";
import {list, make} from "./server.js";

const OPEN = {"access-control-allow-origin": "*", "access-control-allow-methods": "GET, POST, DELETE, OPTIONS", "access-control-allow-headers": "*", "access-control-expose-headers": "mcp-session-id, mcp-protocol-version"};

const page = url => `<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Trade tracker for AI assistants</title>
<style>body{font:18px/1.5 system-ui,sans-serif;max-width:640px;margin:48px auto;padding:0 20px;color:#1c1917;background:#fafaf9}code{display:block;padding:14px;background:#e7e5e4;overflow-wrap:anywhere}</style>
<h1>It's working</h1><p>Add this address to your AI assistant as a custom connection. No sign-in is needed.</p><code>${url}/mcp</code>
<h2>What your assistant can then do</h2><ul>${list.map(t => `<li>${t.title}</li>`).join("")}</ul>
<p>It can only read public disclosures. It can't trade or see your accounts. This isn't investment advice.</p><p><a href="https://andresgiven.github.io/trade-tracker/">Open the trade tracker</a></p></html>`;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") return new Response(null, {status: 204, headers: OPEN});
    if (url.pathname === "/" && request.method === "GET") return new Response(page(url.origin), {headers: {"content-type": "text/html; charset=utf-8"}});
    if (url.pathname !== "/mcp" && url.pathname !== "/mcp/") return new Response("Not found", {status: 404, headers: OPEN});
    const r = await createMcpHandler(() => make(env), {maxRequestBodySize: 64 * 1024}).fetch(request);
    const headers = new Headers(r.headers);
    for (const [k, v] of Object.entries(OPEN)) headers.set(k, v);
    return new Response(r.body, {status: r.status, headers});
  }
};

# MCP

MCP (Model Context Protocol) server integrations.

| Integration | Purpose |
|:---|:---|
| `burp-mcp-client/` | Burp Suite proxy integration — pipe Claude requests through Burp for interception |
| `caido-mcp-client/` | Caido proxy integration — alternative to Burp for request interception |
| `hackerone-mcp/` | HackerOne public API — Hacktivity, program stats, scope and policy lookup |

Registered in `.omp/mcp.json` (burp and caido ship `enabled: false` — flip
with `/mcp enable burp` / `/mcp enable caido` once the API keys and local
proxy are set up; hackerone is public and enabled by default).

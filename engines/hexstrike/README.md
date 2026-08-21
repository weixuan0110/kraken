# HexStrike engine (optional, external MCP)

Like `engines/strix/`, this is a pointer — not a copy. HexStrike AI
(github.com/0x4m4/hexstrike-ai) lives in the sibling checkout at
`../../hexstrike` and plugs into Kraken as an **MCP server**, exposing 150+
security tools (nmap, nuclei, sqlmap, ffuf, gobuster, metasploit, hydra,
plus cloud/k8s/binary-analysis tooling) to the agent through
`.omp/mcp.json`.

It is registered in `.omp/mcp.json` as `hexstrike`, **disabled by default**.
Enable it only for an active engagement (`/mcp enable hexstrike`), and only
under `/pentest` or `/bugbounty` — the `.omp/hooks/pre/kraken.ts` hook blocks
every HexStrike tool call while `KRAKEN_MODE=recon-only`, because it drives
active/exploitative tools that have no place in read-only intel gathering.

## Architecture

HexStrike is two processes:

```
  Kraken (omp)  ──MCP(stdio)──►  hexstrike_mcp.py  ──HTTP──►  hexstrike_server.py
                                  (the MCP bridge)             (Flask :8888, runs the tools)
```

- `hexstrike_server.py` — the Flask server that actually shells out to the
  150+ tools. You run this yourself; it must be reachable at the URL below.
- `hexstrike_mcp.py --server <url>` — the MCP bridge omp launches (per
  `.omp/mcp.json`) that forwards tool calls to the server.

The underlying security tools (nmap, sqlmap, …) must be installed on the
machine running `hexstrike_server.py`. HexStrike gracefully degrades — tools
that aren't installed simply aren't offered.

## Prerequisites & startup

```bash
# 1. one-time: install HexStrike's Python deps in its own venv
cd ../hexstrike
python3 -m venv hexstrike_env
source hexstrike_env/bin/activate
python3 -m pip install -r requirements.txt

# 2. start the tool server (leave running for the engagement)
python3 hexstrike_server.py         # listens on 127.0.0.1:8888 by default

# 3. in Kraken, point the MCP bridge at it (default already matches):
export HEXSTRIKE_SERVER="http://127.0.0.1:8888"
#    then enable the server inside omp:
#    /mcp enable hexstrike
```

If the server runs on another host/port, set `HEXSTRIKE_SERVER` before
starting omp; `.omp/mcp.json` reads it via `${HEXSTRIKE_SERVER:-...}`.

## Safety notes

- **Autonomous execution.** HexStrike can run tools without a per-call
  prompt. Keep destructive tools behind `/pentest`'s `--paranoid` checkpoint
  and confirm scope/RoE before enabling it.
- **Scope.** HexStrike does not know Kraken's scope. Confirm every target you
  hand it is inside `KRAKEN_SCOPE_DOMAINS`; the recon-only hook is a blast-
  radius limiter, not a substitute for checking scope in active modes.
- **Never in recon-only.** Enforced by the hook — don't try to route around
  it.

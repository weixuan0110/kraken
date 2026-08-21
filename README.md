# Kraken

A unified offensive-security agent running on [omp](https://omp.sh) — built
by combining the best parts of [strix](../strix), [PiRanha](../PiRanha) /
[bughunter-ai](../bughunter-ai), and [claude-bug-bounty](../claude-bug-bounty)
into one project, with four explicit operating modes and a hard, code-level
guardrail for the one that matters most: never touching target state.

The model/provider omp runs on is your own choice — configure it in omp
directly (`/model`, `modelRoles`, `~/.omp/agent/config.yml`). Nothing here
pins a vendor or model.

## Modes

- **`/recon-only <target>`** — intel-led reconnaissance. Every HTTP call goes
  through a wrapper (`tools/safe_http.py`) that rejects anything except
  GET/HEAD/OPTIONS **in code**, not just by prompt instruction, and a native
  omp `tool_call` hook (`.omp/hooks/pre/kraken.ts`) blocks the same pattern
  automatically as a second layer. Use this to map attack surface before an
  engagement is scoped for active testing.
- **`/bugbounty <target>`** — the full recon → learn → hunt → validate →
  report pipeline, scope-checked against the program's published rules.
- **`/pentest <target> [--deep]`** — authorized active testing and
  exploitation once scope/RoE is confirmed. `--deep` hands the target to the
  [strix](../strix) engine for a Docker-sandboxed autonomous run.
- **`/report-capture <target> <finding>`** — screenshot (via omp's native
  `browser` tool) and screen-recording evidence for a finding already
  reproduced, for use in the final report.
- **`/autoreport <target> <finding>`** — after validation, auto-generates the
  full deliverable: **impact**, **remediation**, the platform report, and
  **one runnable `poc.sh`** that replays the bug and prints PASS/FAIL. The
  PoC script is scope-gated (re-checks `scope_checker.py` before every
  request) and emits state-changing steps commented-out.
- **`/swarm <target> [type]`** — the big one: fans out the whole specialist
  **swarm**. PiRanha's routing table (`tools/agent_router.py`) picks which of
  53 specialists to deploy for the engagement, in ordered parallel groups;
  the `kraken-orchestrator` agent spawns them strix-style as parallel omp
  subagents (concurrency-capped), then validates, chains, and auto-reports
  every confirmed finding.

## The `kraken` binary

Like PiRanha's `piranha`, Kraken ships a single self-contained launcher
compiled from `cli/kraken.ts` (`bun build --compile`). It classifies the
target, resolves the deployment plan, sets `KRAKEN_MODE` + scope so the
`safe_http.py` gate and the omp hook are in force, and launches omp inside the
repo (so `.omp/` is discovered):

```bash
./install.sh                       # build + install onto PATH (installs bun if needed)
kraken doctor
kraken recon example.com --dry-run
kraken swarm https://app.example.com web --max-parallel 8
```

`kraken plan|agents|engagements|classify` run standalone (no harness). Every
mode's kickoff **requires confirming authorization in-session** — Kraken never
emits PiRanha's blanket "pre-authorized, don't pause to ask" prompt.

Install and first run: **`SETUP.md`**. Full orientation: `.omp/AGENTS.md`.
Exact per-mode guardrails: `rules/modes.md`.

## Tooling

Kraken bundles its own recon/scanner toolbox (`tools/`) and skill library
(`.omp/skills/`), 53 vuln/platform specialist agents plus a swarm
orchestrator (`.omp/agents/`), and wires in two optional heavy engines:

- **strix** (`/pentest --deep`) — Docker-sandboxed autonomous exploitation.
- **HexStrike AI** — 150+ security tools (nmap, nuclei, sqlmap, ffuf,
  metasploit, cloud/k8s/binary) over MCP. Disabled by default; **blocked in
  `/recon-only`**; enable with `/mcp enable hexstrike`.

Plus `burp` / `caido` proxy MCPs and the public `hackerone` MCP.

## Why this exists

`strix` is a strong autonomous runtime but its own thing (Docker, its own
LLM loop) — it's wired in here as an optional engine, not duplicated.
`PiRanha`/`bughunter-ai` contribute 25 sharp vuln/platform specialist
personas but no scope enforcement or audit trail of their own — those are
ported into `.omp/agents/` (converted to omp's task-agent frontmatter), each
re-gated to this repo's authorization rule. `claude-bug-bounty` already had
the most complete plugin-style structure of the four (commands, agents,
skills, a deterministic scope checker, an audit log) — it's the chassis
everything else was ported onto, moved from its original Claude-Code-plugin
layout to omp's native `.omp/` discovery conventions.

## Safety

Every mode requires the user to confirm authorization for the target before
the first request. Every request is scope-checked
(`tools/scope_checker.py`, deny-wins) and logged
(`hunt-memory/audit.jsonl`). `/recon-only` additionally hard-blocks any
state-changing method in two places: `tools/safe_http.py` (what the agent is
told to route through) and `.omp/hooks/pre/kraken.ts` (a `tool_call` hook
that blocks the same pattern automatically, whether or not the agent used
the wrapper) — see `tests/test_safe_http.py` for the enforced behavior.

## Tests

```bash
python3 -m pytest tests/ -q
```

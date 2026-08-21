# Kraken — setup

Kraken runs on **omp** (Oh My Pi, https://omp.sh). This is the one-time
setup to get the whole platform working.

## 0. Quick start — the `kraken` binary

Kraken ships a single self-contained launcher binary (like PiRanha's
`piranha`), compiled from `cli/kraken.ts` with `bun build --compile`.

```bash
git clone https://github.com/weixuan0110/kraken.git
cd kraken
./install.sh                 # installs bun if missing, builds dist/kraken, puts it on PATH
kraken doctor                # checks omp + python3 + repo discovery + engines
kraken recon example.com --dry-run
```

The binary classifies the target, resolves the PiRanha deployment plan, wires
`KRAKEN_MODE` + scope into the environment (so `tools/safe_http.py` and the
`.omp/hooks/pre/kraken.ts` hook are in force), and launches omp inside the repo
so `.omp/` is auto-discovered. Commands:

```
kraken recon <target>          # RECON-ONLY: GET/HEAD/OPTIONS, hard-blocked in code
kraken bugbounty <target>      # program-scoped hunt pipeline
kraken pentest <target> [--deep]  # authorized active testing (--deep → strix)
kraken swarm <target> [type]   # full specialist swarm, PiRanha routing + strix-style
kraken report <target> <id>    # impact + remediation + report + runnable poc.sh
kraken plan <target|type>      # deterministic deployment plan (no harness needed)
kraken agents <type> | engagements | classify <target> | doctor | completions <shell>
```

Add `--dry-run` to any mode to print the plan + environment + kickoff without
launching. The sections below are for building/running from source manually.

## 1. Install omp

```bash
curl -fsSL https://omp.sh/install | sh        # installs to ~/.local/bin
export PATH="$HOME/.local/bin:$PATH"           # add to ~/.zshrc / ~/.bashrc
omp --version
```

Configure a model/provider inside omp the way you prefer (`/model`, or
`~/.omp/agent/config.yml`) — Kraken pins nothing.

## 2. Get the repos

Kraken expects its sibling engines one directory up (`../strix`,
`../hexstrike`). The intended layout:

```
AI/
├── kraken/        ← this repo (run omp from here)
├── strix/         ← optional deep-exploitation engine (/pentest --deep)
├── hexstrike/     ← optional 150+ tool MCP engine
├── PiRanha/       ← source of the specialist personas (already ported in)
└── bughunter-ai/  ← PiRanha's twin (already ported in)
```

## 3. Python deps for Kraken's own tools

```bash
cd kraken
python3 -m pip install -r requirements.txt      # scanners, memory, MCP helpers
python3 -m pytest tests/ -q                       # sanity check (safe_http + poc_scaffold gates)
```

## 4. Launch

```bash
cd kraken
omp
```

omp auto-discovers `.omp/AGENTS.md`, `.omp/RULES.md` (sticky authorization
rule), the slash commands under `.omp/commands/`, the task agents under
`.omp/agents/`, the skills under `.omp/skills/`, the hook at
`.omp/hooks/pre/kraken.ts`, and the MCP servers in `.omp/mcp.json`.

Then pick a mode:

```
/recon-only target.com        # intel only, GET/HEAD/OPTIONS hard-enforced
/bugbounty  target.com        # full hunt pipeline
/pentest    target.com        # active testing (add --deep for strix)
```

…or launch the whole specialist swarm in one command:

```
/swarm target.com             # infer engagement type
/swarm target.com web         # force type; see: python3 tools/agent_router.py --list
```

`/swarm` deploys the PiRanha routing plan (which of 53 specialists, in which
parallel groups) as strix-style parallel omp subagents, then validates,
chains, and auto-reports every confirmed finding. Watch them live with
`Alt+A` (Agent Hub).

## 5. Optional engines

### strix (deep autonomous exploitation — `/pentest --deep`)

```bash
cd ../strix && ./scripts/install.sh          # needs Docker
export STRIX_LLM="anthropic/claude-..." LLM_API_KEY="..."
```
Details: `engines/strix/README.md`.

### HexStrike (150+ security tools, MCP)

```bash
cd ../hexstrike
python3 -m venv hexstrike_env && source hexstrike_env/bin/activate
python3 -m pip install -r requirements.txt
python3 hexstrike_server.py                  # Flask server on :8888, leave running
```
Then in omp: `/mcp enable hexstrike`. Details: `engines/hexstrike/README.md`.
HexStrike is disabled by default and **blocked in `/recon-only`**.

### Proxy / platform MCPs

`.omp/mcp.json` also ships `burp`, `caido` (both disabled — set the API key,
start the proxy, then `/mcp enable burp`), and `hackerone` (public, enabled).

## 6. The reporting deliverable

After a finding is validated, one command produces the whole package:

```
/autoreport target.com idor-invoice-download
```

→ `findings/target.com/idor-invoice-download/` with `report.md`,
`impact.md`, `remediation.md`, `evidence/`, and `poc/poc.sh` — a single
runnable, scope-gated script that replays the bug and prints PASS/FAIL.

## Safety recap

- Authorization is confirmed every session, every mode (`.omp/RULES.md`).
- Every request is scope-checked (`tools/scope_checker.py`) and logged
  (`hunt-memory/audit.jsonl`).
- `/recon-only` blocks non-GET/HEAD/OPTIONS and HexStrike in code, in two
  independent places (`tools/safe_http.py` + the `.omp/hooks/pre/kraken.ts`
  hook).

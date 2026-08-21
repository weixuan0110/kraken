# Kraken

Unified offensive-security agent, running on **omp** (github.com/can1357/oh-my-pi).
Combines:

- **claude-bug-bounty**'s plugin structure — commands, agents, skills, a
  deterministic scope checker, and an append-only audit log — as the base,
  ported to omp's native `.omp/` discovery layout.
- **PiRanha**'s full set of 53 vuln/platform specialist agent personas,
  converted to omp's task-agent frontmatter (`name`/`description` +
  body-as-systemPrompt) and re-gated to inherit — not grant — this session's
  confirmed scope. Plus PiRanha's engagement **routing table**
  (`tools/agent_router.py`) that maps an engagement type to an ordered plan of
  which specialists to deploy in which parallel groups.
- **strix** as an optional external engine (`engines/strix/`) that
  `/pentest --deep` can hand a target to for a Docker-sandboxed autonomous
  exploitation run, when the user has it installed.
- **HexStrike AI** (`engines/hexstrike/`) as an optional MCP engine adding
  150+ security tools (nmap, nuclei, sqlmap, ffuf, metasploit, cloud/k8s/
  binary tooling). Registered in `.omp/mcp.json` disabled-by-default; usable
  only in active modes — the recon-only hook blocks it.

The model/provider running this agent is configured by the user directly in
omp (`/model`, `modelRoles`, `~/.omp/agent/config.yml`) — nothing in this
project pins a specific model or vendor.

## Operating rule, every mode

See `.omp/RULES.md` — it's loaded as an always-apply sticky rule so it stays
in force for the whole session, not just the opening context. Summary: Kraken
is operator-directed. The target you launch against (the host(s) in
`KRAKEN_SCOPE_DOMAINS`, which the `kraken` binary sets from the target you
name) is the sanctioned engagement — run the pipeline autonomously against it
without stopping to re-confirm. The one hard boundary is scope: stay on the
operator's target, never fan out onto third-party hosts. `/recon-only` is
additionally read-only (GET/HEAD/OPTIONS), enforced in code.

## Pick a mode first

| Mode | Command | What it allows |
|---|---|---|
| Intel-led recon | `/recon-only <target>` | GET/HEAD/OPTIONS only, **hard-blocked in two independent places**: the `tool_call` hook in `.omp/hooks/pre/kraken.ts`, and `tools/safe_http.py` for anything routed through it explicitly. No exploitation, no PoC. |
| Bug bounty | `/bugbounty <target>` | Full program-scoped hunting pipeline: recon → learn → hunt → validate → report. |
| Active pentest | `/pentest <target> [--deep]` | Full exploitation once scope/RoE is confirmed; `--deep` hands off to strix. |
| Evidence capture | `/report-capture <target> <finding>` | Screenshots and screen recording via omp's native `browser` tool, for a finding already reproduced under one of the above. |
| Full deliverable | `/autoreport <target> <finding>` | After validation, auto-generate impact + remediation + report + a single runnable `poc.sh` test script into the finding folder. |
| Specialist swarm | `/swarm <target> [type]` | Fan out the whole specialist swarm — PiRanha routing + strix-style parallel subagents — then validate, chain, and auto-report. |

`/mode <name>` sets the mode explicitly if you're not starting from one of
the four commands above. Full guardrails for each mode:
**`rules/modes.md`** — command docs point here rather than restating the
rules; if they ever disagree, `rules/modes.md` wins.

## The swarm — PiRanha structure, strix style

`/swarm <target> [type]` runs a full multi-agent assessment through the
`kraken-orchestrator` agent (`spawns: "*"`):

1. **Routing table (PiRanha structure).** `tools/agent_router.py` maps an
   engagement type (web, api, llm, android, ios, cloud-aws/azure/gcp,
   kubernetes, network, binary, firmware, recon, …; plus aliases like
   `ai`→llm, `aws`→cloud-aws) to an ordered list of **groups**. Specialists
   inside a group run in **parallel**; groups run **sequentially**.
   `ValidatorAgent` then `ExploitChainAgent` are appended to every plan. 16
   engagements, 52 distinct specialists, all resolving to real agent files
   (`python3 tools/agent_router.py --validate`).
2. **Parallel fan-out (strix style).** The orchestrator spawns one omp
   subagent per specialist per group via the `task` tool — concurrency-capped
   (default 6-8 at a time), de-duplicated against what's already running
   (watch in the Agent Hub, `Alt+A`), each returning a **structured** finding
   list. Like strix's `create_agent`/`wait_for_agents` coordinator, but on
   omp's native subagent runtime.
3. **Validate → chain → report.** Survivors get CVSS-scored, chained into
   higher-impact paths, and each becomes a full `/autoreport` deliverable
   (impact + remediation + report + runnable `poc.sh`).

Everything persists under `swarm/<target>/` and `findings/`.

## The two things that make `/recon-only` real, not aspirational

1. **`.omp/hooks/pre/kraken.ts`** — a native omp `tool_call` hook. It
   inspects every `bash` tool call while `KRAKEN_MODE=recon-only` and
   blocks (before execution, via the documented `{ block: true, reason }`
   contract) anything that looks like curl/httpx/wget with a non-GET/HEAD/
   OPTIONS method or a payload flag, plus a short list of forbidden tools
   (sqlmap, POST-mode ffuf, credential-spray tools). This fires regardless
   of what the model does — it isn't relying on the agent choosing to be
   careful.
2. **`tools/safe_http.py`** — the explicit, testable version of the same
   logic (`tests/test_safe_http.py`, 18 cases) that mode docs tell the agent
   to route curl-style calls through directly, with proper scope-checking
   and audit logging built in.

Every mode, hook or no hook, logs every request to
`hunt-memory/audit.jsonl` and scope-checks every URL via
`tools/scope_checker.py` (deny-wins, default-deny) before touching it.

## Layout

```
.omp/
  AGENTS.md     — this file (native project context, highest discovery priority)
  RULES.md      — sticky, always-apply authorization + recon-only rule
  commands/     — /mode /pentest /bugbounty /recon-only /report-capture, plus the
                  full claude-bug-bounty command set (/scope /recon /hunt /validate
                  /report /chain /intel /triage ...) — native omp slash commands
  agents/       — omp task-agent definitions: kraken-orchestrator (the swarm
                  conductor, spawns:*), autopilot, recon-agent, validator,
                  report-writer, chain-builder, credential-hunter, token-auditor,
                  web3-auditor, plus 53 ported PiRanha specialists (XSS, SQLi,
                  SSRF, IDOR, SSTI, cloud/AWS/Azure/GCP/k8s, AD, mobile, memory
                  corruption, business logic, ...)
  skills/       — bug-bounty, bb-methodology, web2-recon, web2-vuln-classes,
                  report-writing, triage-validation, graphql-audit, mobile-pentest,
                  cicd-security, credential-attack, web3-audit, meme-coin-audit,
                  argus, client-reverse, security-arsenal
  hooks/pre/kraken.ts — the tool_call/session_start/session_shutdown hook above
  mcp.json      — burp, caido, hackerone, and hexstrike (150+ tools) MCP servers
                  (burp/caido/hexstrike disabled by default; enable per engagement)
tools/          — scope_checker.py (scope gate), safe_http.py (hard method gate),
                  agent_router.py (engagement -> specialist deployment plan),
                  poc_scaffold.py (generates the runnable poc.sh), screen_record.sh
                  (evidence capture), plus the full claude-bug-bounty toolbox
                  (recon, scanners, JWT/CORS/CRLF/NoSQLi checkers, ...)
memory/         — audit_log.py, schemas.py, pattern_db.py, rotation.py — the
                  audit trail and hunt memory; schemas.py/audit_log.py carry a
                  `mode` field on every audit entry
rules/          — hunting.md, reporting.md (unchanged), modes.md (source of
                  truth for the four modes)
engines/strix/  — pointer + invocation docs for the optional strix engine
                  (../strix), used only by /pentest --deep
engines/hexstrike/ — pointer + setup docs for the optional HexStrike MCP engine
                  (../hexstrike), 150+ tools; active modes only
tests/          — full pytest suite ported from claude-bug-bounty, plus
                  tests/test_safe_http.py for the method gate
```

## What was deliberately left out

PiRanha's root `SKILL.md` carried a "MANDATORY: Voice Notification" block
and a line asserting the user is "pre-authorized... execute without
friction." Neither was ported. Kraken confirms scope/authorization at the
start of a session instead of trusting a blanket claim baked into a config
or persona file — see `.omp/RULES.md`.

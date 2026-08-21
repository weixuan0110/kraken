---
description: Launch the full specialist swarm on a target — PiRanha routing + strix-style parallel subagent fan-out, then validate, chain, and auto-report. Usage: /swarm <target> [engagement-type]
---

# /swarm

Run a complete multi-agent assessment: resolve which specialists to deploy
for the engagement, fan them out in parallel via omp subagents, validate and
chain the results, and produce the finished deliverable for every confirmed
finding.

This is the orchestrated version of `/pentest` / `/bugbounty` — instead of
you driving one bug class at a time, the `kraken-orchestrator` agent runs the
whole PiRanha deployment plan as a strix-style swarm.

## Usage

```
/swarm target.com              # infer engagement type from the target
/swarm target.com web          # force engagement type
/swarm api.target.com api
/swarm chatbot.target.com ai   # alias -> llm
/swarm target-aws-account aws  # alias -> cloud-aws
```

Engagement types & aliases: `python3 tools/agent_router.py --list`.

## What it does

1. **Preconditions** — requires a mode + scope set (`/pentest`, `/bugbounty`,
   or `/recon-only` first). Confirms authorization.
2. **Resolve the plan** — `tools/agent_router.py --engagement <type>` returns
   ordered groups of specialists (parallel within a group, sequential across
   groups) + the skills to auto-load. 16 engagement types, 52 specialists.
3. **Recon + app-understanding** — ensures `recon/<target>/` exists and writes
   an app profile the hunters read.
4. **Fan out** — spawns one subagent per specialist per group, in parallel,
   capped to a sane concurrency (default 6-8 at a time). Watch them live in
   omp's Agent Hub (`Alt+A`). Each returns structured findings.
5. **Validate → chain** — `ValidatorAgent` kills false positives and scores
   CVSS; `ExploitChainAgent` correlates survivors into higher-impact chains.
6. **Auto-report** — runs `/autoreport` for each validated finding/chain:
   impact + remediation + report + a runnable `poc.sh`. Engagement summary in
   `swarm/<target>/summary.md`.

## Mode behavior

- **`/recon-only`** — `/swarm` runs only the `recon` engagement (passive
  specialists: ReconAgent, SubdomainTakeoverAgent, SecretsExposureAgent). All
  active-testing specialists and HexStrike are blocked by the hook. No PoC
  delivery.
- **`/pentest` / `/bugbounty`** — full plan for the engagement type, active
  testing allowed once scope/RoE is confirmed.

## Direct invocation

`/swarm` hands off to the `kraken-orchestrator` agent
(`.omp/agents/kraken-orchestrator.md`). You can also spawn it directly with
omp's `task` tool, or watch/steer any specialist from the Agent Hub.

## Concurrency & cost

The web engagement alone deploys 24 hunters. The orchestrator batches them
(`--max-parallel`, default 6-8) to respect target rate limits and your LLM
budget — it does not launch all of them at once. Set a smaller batch for
rate-limited targets.

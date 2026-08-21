---
description: Full bug bounty workflow for a program-scoped target — recon, learn, hunt, validate, report. Thin wrapper around the existing pipeline, namespaced under Kraken. Usage: /bugbounty <target>
---

# /bugbounty

Program-scoped hunting. This mode doesn't introduce a new pipeline — it's
the existing, already-solid claude-bug-bounty workflow, run under Kraken.
Full rules: `rules/modes.md`.

## Step 0

```bash
export KRAKEN_MODE=bugbounty
export KRAKEN_SCOPE_DOMAINS="..."   # from /scope against the program page
export KRAKEN_SCOPE_EXCLUDE="..."
export KRAKEN_AUDIT_LOG="hunt-memory/audit.jsonl"
```

Run `/scope <asset>` first, every time — see `.omp/commands/scope.md`. Out-of-scope
reports get programs to close tickets and researchers banned; this is not
optional.

## Pipeline

1. `/scope` — confirm the asset, check safe harbor.
2. `/recon` / `/surface` — asset discovery, fingerprinting.
3. `/intel` — CVEs, disclosed reports, untested new features.
4. `/hunt` — vulnerability hunting, using `.omp/agents/specialists/*` and
   `.omp/skills/web2-vuln-classes` for the relevant bug class. Governed by
   `rules/hunting.md`'s kill-fast rules (no theoretical bugs, 5-minute rule,
   one-hour rule, A->B chain hunting).
5. `/validate` — 4 validation gates, before writing anything up.
6. `/chain` — if this bug pairs with another for a bigger chain.
7. `/report-capture` — screenshots/recording for evidence (see that doc).
8. `/autoreport` — full deliverable: impact + remediation + report + a
   runnable `poc.sh` test script, all into the finding folder. (Or `/report`
   alone for just the submission writeup.)

## Heavier tooling (optional)

150+ tools via the HexStrike MCP engine are available in this mode once
enabled (`/mcp enable hexstrike`; see `engines/hexstrike/`). Confirm each
target is in `KRAKEN_SCOPE_DOMAINS` before handing it to HexStrike.

See `.omp/skills/bug-bounty/SKILL.md` and `.omp/skills/bb-methodology/SKILL.md` for
the full methodology behind each step — this command doc is just the
sequencing under Kraken's mode/scope conventions.

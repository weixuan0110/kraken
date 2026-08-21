---
description: Switch Kraken's operating mode and print that mode's guardrails before doing anything else. Usage: /mode pentest|bugbounty|recon-only|report
---

# /mode

Set the session's operating mode. This is the first command of every Kraken
session unless one of `/pentest`, `/bugbounty`, `/recon-only`, or
`/report-capture` is invoked directly (each of those sets its own mode as
step 0 of its own doc).

## Usage

```
/mode recon-only
/mode bugbounty
/mode pentest
/mode report
```

## What this does

1. Ask the user for the target and confirm authorization exists (owned
   asset / signed RoE / in-scope bug bounty program) if it isn't already
   established this session. Do not proceed without it — this applies in
   every mode, `recon-only` included.
2. Set for the rest of the session:
   ```
   export KRAKEN_MODE=<mode>
   export KRAKEN_SCOPE_DOMAINS="<comma-separated in-scope patterns>"
   export KRAKEN_SCOPE_EXCLUDE="<comma-separated excluded patterns>"
   ```
3. Print the guardrails for that mode from `rules/modes.md` so the user sees
   exactly what is and is not allowed before work starts.
4. Route to the matching command doc for the actual workflow:
   - `pentest` -> `.omp/commands/pentest.md`
   - `bugbounty` -> `.omp/commands/bugbounty.md`
   - `recon-only` -> `.omp/commands/recon-only.md`
   - `report` -> `.omp/commands/report-capture.md`

## Rule

`rules/modes.md` is the source of truth for what each mode allows — this
command only sets the environment and hands off. If you're ever unsure
whether an action is allowed in the current mode, read that file before
acting, don't guess.
